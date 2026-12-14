"""Shared bounded JSON parsing for Gateway protocol fronts."""

import asyncio
import json
from typing import Any

from starlette.requests import Request


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def _unique_pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for key, value in items:
        if key in values:
            raise ValueError("Duplicate JSON member")
        values[key] = value
    return values


async def read_json(request: Request, limit: int) -> tuple[bytes, Any]:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise ValueError("Expected JSON")
    if request.headers.get("content-encoding", "identity").lower() != "identity":
        raise ValueError("Unsupported content encoding")
    body = bytearray()
    async with asyncio.timeout(10):
        async for chunk in request.stream():
            if len(body) + len(chunk) > limit:
                raise ValueError("Request body is too large")
            body.extend(chunk)
    data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_pairs)
    canonical_json(data)
    return bytes(body), data
