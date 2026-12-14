"""Bounded OpenAI-style model calls through the registered external gateway."""

import asyncio
import json
import logging
import math
import time
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal, TypeVar
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from api.dependencies import adapters_of
from api.services.gateway_caller import bind_payload, external_context, recheck_external, refuse
from api.services.gateway_usage import close_unsettled, price, settle
from api.services.gateway_wire import canonical_json, read_json
from api.services.model_calls import ModelCallFailed, build_model_caller
from gateway import ActionKind, Decision, EnforcementContext, GatewayDenied
from ports.embeddings import EmbeddingPort, Embeddings
from ports.llm import Completion, LLMPort
from ports.models import ModelUse, ResolvedModel

router = APIRouter(tags=["gateway-models"])
logger = logging.getLogger(__name__)
_KIND = ActionKind.MODEL_INVOKE
_MAX_BODY = 128 * 1024
_MAX_RESPONSE = 512 * 1024
_MODEL = r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}$"
Text = Annotated[str, Field(min_length=1, max_length=24000)]
T = TypeVar("T")


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    role: Literal["system", "developer", "user", "assistant"]
    content: Text


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    model: str = Field(pattern=_MODEL)
    messages: list[Message] = Field(min_length=1, max_length=32)
    max_tokens: int = Field(default=512, ge=1, le=4096)
    temperature: float | None = Field(default=None, ge=0, le=2)
    stream: bool = False


class EmbeddingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    model: str = Field(pattern=_MODEL)
    input: Text | Annotated[list[Text], Field(min_length=1, max_length=16)]
    encoding_format: Literal["float"] = "float"


def _canonical(model: BaseModel) -> bytes:
    return canonical_json(model.model_dump(mode="json"))


async def _body(request: Request, schema: type[ChatRequest] | type[EmbeddingRequest]) -> ChatRequest | EmbeddingRequest:
    _, data = await read_json(request, _MAX_BODY)
    return schema.model_validate(data)


def _error(code: str, status: int, headers: dict[str, str] | None = None) -> JSONResponse:
    messages = {
        "request_context_missing": "Agent ID, run ID, purpose and trace headers are required.",
        "request_invalid": "The request does not meet the supported model API contract.",
        "decision_unrecorded": "The gateway could not persist the decision.",
        "service_unavailable": "A gateway dependency is unavailable.",
        "public_model_unknown": "The model is not configured for this operation.",
        "provider_error": "The provider could not complete the request.",
        "timeout": "The provider did not complete the request before its deadline.",
    }
    return JSONResponse(
        {"error": {"message": messages.get(code, "The gateway denied the request."),
                   "type": "server_error" if status >= 500 else "invalid_request_error",
                   "param": None, "code": code}},
        status_code=status, headers=headers,
    )


def _denied(exc: GatewayDenied) -> JSONResponse:
    code = exc.decision.reason
    statuses = {
        "credential_expired": 401, "request_context_missing": 400, "request_invalid": 400, "query_blocked": 400,
        "public_model_unknown": 404, "rate_limit_exceeded": 429, "model_concurrency_limit": 429,
        "daily_token_budget_exceeded": 429, "cost_cap_exceeded": 429, "model_breaker_open": 503,
        "decision_unrecorded": 503, "dependency_unavailable": 503, "internal_error": 503,
    }
    headers = dict(exc.decision.headers)
    if exc.decision.decision_id is not None:
        headers["X-Decision-ID"] = str(exc.decision.decision_id)
    return _error(code, statuses.get(code, 403), headers)


async def _abort_on_disconnect(request: Request, operation: Awaitable[T]) -> T:
    async def wait_disconnect() -> None:
        while (await request.receive())["type"] != "http.disconnect":
            pass

    worker = asyncio.ensure_future(operation)
    disconnected = asyncio.create_task(wait_disconnect())
    try:
        await asyncio.wait((worker, disconnected), return_when=asyncio.FIRST_COMPLETED)
        if worker.done():
            return worker.result()
        raise asyncio.CancelledError
    finally:
        for task in (worker, disconnected):
            if not task.done():
                task.cancel()
        await asyncio.gather(worker, disconnected, return_exceptions=True)


def _usage(result: Completion | Embeddings) -> tuple[int, int]:
    incoming: int | None
    outgoing: int
    if isinstance(result, Completion):
        if not result.usage_known or len(result.text.encode()) > _MAX_RESPONSE:
            raise ValueError("Provider usage missing or output too large")
        incoming, outgoing = result.tokens_in, result.tokens_out
    else:
        incoming, outgoing = result.tokens_in, 0
    if type(incoming) is not int or type(outgoing) is not int or not (0 <= incoming <= 10000000 and 0 <= outgoing <= 10000000):
        raise ValueError("Provider usage is unavailable")
    return incoming, outgoing


def _encode(value: dict[str, Any]) -> bytes:
    payload = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(payload) > _MAX_RESPONSE:
        raise ValueError("Provider output too large")
    return payload


def _chat_reply(data: ChatRequest, result: Completion, identifier: str, created: int, usage: dict[str, int]) -> Response:
    base = {"id": identifier, "created": created, "model": data.model}
    reason = result.finish_reason if result.finish_reason in ("stop", "length", "content_filter") else "stop"
    if not data.stream:
        return Response(_encode({**base, "object": "chat.completion", "choices": [{
            "index": 0, "message": {"role": "assistant", "content": result.text}, "finish_reason": reason,
        }], "usage": usage}), media_type="application/json")
    events = [
        _encode({**base, "object": "chat.completion.chunk", "choices": [
            {"index": 0, "delta": delta, "finish_reason": finish},
        ]}) for delta, finish in [
            ({"role": "assistant"}, None), ({"content": result.text}, None), ({}, reason),
        ]
    ]
    return StreamingResponse(iter([*(b"data: " + event + b"\n\n" for event in events), b"data: [DONE]\n\n"]),
                             media_type="text/event-stream", headers={"Cache-Control": "no-store"})


async def _execute(request: Request, schema: type[ChatRequest] | type[EmbeddingRequest]) -> Response:
    request.state.gateway_usage_managed = True
    try:
        ctx = await external_context(request, _KIND)
    except GatewayDenied as exc:
        return _denied(exc)
    try:
        data = await _body(request, schema)
    except (ValueError, ValidationError, RecursionError, TimeoutError):
        try:
            await refuse(ctx, _KIND, "request_invalid")
        except GatewayDenied as exc:
            return _denied(exc)
        raise AssertionError("unreachable") from None
    async def recheck() -> None:
        await recheck_external(request, ctx, _KIND)

    return await execute_model(request, ctx, data, recheck)


async def execute_model(
    request: Request, ctx: EnforcementContext, data: ChatRequest | EmbeddingRequest, recheck: Callable[[], Awaitable[None]],
) -> Response:
    bind_payload(ctx, _canonical(data))
    settings = request.app.state.gateway_settings
    adapters = adapters_of(request)
    route = settings.gateway_model_routes.get(data.model)
    decision_id: UUID | None = None
    dispatched = False
    principal = ctx.principal
    assert principal is not None

    async def before_dispatch(decision: Decision, _model: ResolvedModel) -> None:
        nonlocal decision_id, dispatched
        decision_id = decision.decision_id
        if decision_id is None:
            await refuse(ctx, _KIND, "dependency_unavailable")
        await recheck()
        dispatched = True

    async def incomplete() -> None:
        if decision_id is not None:
            try:
                await close_unsettled(ctx.runtime.pool, principal.tenant_id, decision_id,
                                      "unknown" if dispatched else "not_dispatched")
            except Exception:
                logger.warning("Gateway attempt remains pending: decision_id=%s", decision_id)

    try:
        use = ModelUse.COMPLETION if isinstance(data, ChatRequest) else ModelUse.EMBEDDING
        aliases = [] if route is None else route.chat if isinstance(data, ChatRequest) else route.embeddings
        if not aliases:
            await refuse(ctx, _KIND, "public_model_unknown", data.model)

        provider: LLMPort | EmbeddingPort
        invoke: Callable[[ResolvedModel], Awaitable[Completion | Embeddings]]
        if isinstance(data, ChatRequest):
            model_request = data
            provider = adapters.llm
            messages = [item.model_dump() for item in data.messages]
            text = "\n".join(item.content for item in data.messages)
            estimate = len(text.encode()) + data.max_tokens + 8 * len(messages)

            async def chat(model: ResolvedModel) -> Completion:
                if model_request.temperature is None:
                    return await adapters.llm.complete_resolved(model, messages, max_tokens=model_request.max_tokens)
                return await adapters.llm.complete_resolved(
                    model, messages, max_tokens=model_request.max_tokens, temperature=model_request.temperature,
                )

            invoke = chat
        else:
            provider = adapters.embeddings
            inputs = [data.input] if isinstance(data.input, str) else data.input
            text = "\n".join(inputs)
            estimate = len(text.encode())

            async def embed(model: ResolvedModel) -> Embeddings:
                return await adapters.embeddings.embed_resolved(model, inputs)

            invoke = embed

        caller = build_model_caller(adapters, settings, provider)
        result, model, decision = await _abort_on_disconnect(request, caller.proxy_attempt(
            ctx, aliases, use, invoke, before_dispatch, estimated_tokens=estimate, input_text=text,
        ))
        if not isinstance(result, (Completion, Embeddings)):
            raise ValueError("Unsupported provider response")
        incoming, outgoing = _usage(result)
        totals = {"prompt_tokens": incoming, "completion_tokens": outgoing, "total_tokens": incoming + outgoing}
        if isinstance(data, ChatRequest) and isinstance(result, Completion):
            reply = _chat_reply(data, result, f"chatcmpl-{uuid4().hex}", int(time.time()), totals)
        elif isinstance(data, EmbeddingRequest) and isinstance(result, Embeddings):
            wanted = 1 if isinstance(data.input, str) else len(data.input)
            if len(result.vectors) != wanted or any(
                len(vector) != settings.embedding_dim or any(not math.isfinite(value) for value in vector)
                for vector in result.vectors
            ):
                raise ValueError("Provider embedding format is invalid")
            reply = Response(_encode({
                "object": "list", "model": data.model, "usage": {"prompt_tokens": incoming, "total_tokens": incoming},
                "data": [{"object": "embedding", "index": index, "embedding": vector}
                         for index, vector in enumerate(result.vectors)],
            }), media_type="application/json")
        else:
            raise ValueError("Provider result type is invalid")
        assert decision.decision_id is not None
        amount = price(model, incoming, outgoing)
        try:
            await settle(ctx.runtime.pool, principal.tenant_id, decision.decision_id, incoming, outgoing, amount)
        except Exception:
            logger.error("Gateway settlement unavailable: decision_id=%s", decision.decision_id)
            return _error("service_unavailable", 503)
        reply.headers["X-Cost-USD"] = str(amount)
        reply.headers["X-Tokens-In"] = str(incoming)
        reply.headers["X-Tokens-Out"] = str(outgoing)
        reply.headers["X-Decision-ID"] = str(decision.decision_id)
        return reply
    except GatewayDenied as exc:
        await incomplete()
        return _denied(exc)
    except ModelCallFailed as exc:
        await incomplete()
        return _error("timeout" if exc.category == "timeout" else "provider_error", 504 if exc.category == "timeout" else 502)
    except (ValueError, OverflowError, TypeError, KeyError):
        await incomplete()
        return _error("provider_error", 502)
    except asyncio.CancelledError:
        await incomplete()
        raise
    except Exception:
        await incomplete()
        logger.error("Gateway model request failed: request_id=%s", ctx.request_id)
        return _error("service_unavailable", 503)


def _contract(schema: type[ChatRequest] | type[EmbeddingRequest]) -> dict[str, Any]:
    body = schema.model_json_schema()
    if schema is ChatRequest:
        body["properties"]["messages"]["items"] = body.pop("$defs")["Message"]
    names = ("Authorization", "X-Agent-ID", "X-Agent-Run-ID", "X-Agent-Purpose", "traceparent")
    return {
        "requestBody": {"required": True, "content": {"application/json": {"schema": body}}},
        "parameters": [
            {"name": name, "in": "header", "required": True, "schema": {"type": "string"}} for name in names
        ],
    }


@router.post("/chat/completions", openapi_extra=_contract(ChatRequest))
async def chat_completions(request: Request) -> Response:
    return await _execute(request, ChatRequest)


@router.post("/embeddings", openapi_extra=_contract(EmbeddingRequest))
async def embeddings(request: Request) -> Response:
    return await _execute(request, EmbeddingRequest)
