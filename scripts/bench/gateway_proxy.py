"""Benchmark both Gateway protocols against a controlled peer and explicit release floors.

GATEWAY_LOAD_CONFIG points to a private JSON file containing url, profile,
tenant_shape, clients, model, tool, tool_arguments, and floors per route.
Clients carry token, agent_id and purpose. A floor contains requests_per_second,
p95_overhead_ms, and controlled peer_baseline_p95_ms measured on the same host.
"""

import asyncio
import json
import os
import platform
import resource
import statistics
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx

_VERSION = "2026-07-28"


def percentile(samples: list[float], pct: float) -> float:
    ordered = sorted(samples)
    return ordered[round((len(ordered) - 1) * pct)]


async def measure(client: httpx.AsyncClient, cfg: dict, route: str) -> bool:
    workers = min(int(cfg.get("concurrency", 32)), len(cfg["clients"]))
    iterations = int(cfg.get("iterations", 100))
    if not 1 <= workers <= 128 or not 1 <= iterations <= 10000:
        raise ValueError("invalid benchmark concurrency or iterations")
    times: list[float] = []
    errors = 0
    decisions: set[str] = set()

    async def run(caller: dict) -> None:
        nonlocal errors
        for _ in range(iterations):
            headers = {
                "Authorization": "Bearer " + caller["token"], "X-Agent-ID": caller["agent_id"],
                "X-Agent-Run-ID": str(uuid4()), "X-Agent-Purpose": caller["purpose"],
                "traceparent": f"00-{uuid4().hex}-{uuid4().hex[:16]}-01",
            }
            if route == "chat":
                path = "/v1/chat/completions"
                body = {"model": cfg["model"], "messages": [{"role": "user", "content": "Reply ready."}], "max_tokens": 8}
            else:
                path = "/v1/mcp"
                headers.update({
                    "Accept": "application/json, text/event-stream", "Mcp-Protocol-Version": _VERSION,
                    "Mcp-Method": "tools/call", "Mcp-Name": cfg["tool"],
                    **{key: value for key, value in cfg.get("tool_mirrors", {}).items()
                       if key.lower().startswith("mcp-param-")},
                })
                body = {"jsonrpc": "2.0", "id": uuid4().hex, "method": "tools/call", "params": {
                    "name": cfg["tool"], "arguments": cfg["tool_arguments"],
                    "_meta": {"io.modelcontextprotocol/protocolVersion": _VERSION,
                              "io.modelcontextprotocol/clientCapabilities": {}},
                }}
            begin = time.perf_counter()
            try:
                result = await client.post(path, json=body, headers=headers)
                data = result.json()
                decision = result.headers.get("X-Decision-ID")
            except (httpx.HTTPError, ValueError):
                errors += 1
                continue
            expected = "choices" if route == "chat" else "result"
            if result.status_code != 200 or not decision or decision in decisions or expected not in data:
                errors += 1
                continue
            decisions.add(decision)
            times.append((time.perf_counter() - begin) * 1000)

    started = time.perf_counter()
    await asyncio.gather(*(run(caller) for caller in cfg["clients"][:workers]))
    elapsed = time.perf_counter() - started
    if not times:
        print(f"{route}: errors={errors} successful=0")
        return False
    floor = cfg["floors"][route]
    throughput = len(times) / elapsed
    p95 = percentile(times, .95)
    overhead = max(0.0, p95 - float(floor["peer_baseline_p95_ms"]))
    print(f"{route}: success={len(times)} errors={errors} decisions={len(decisions)} throughput={throughput:.2f}"
          f" p50_ms={statistics.median(times):.3f} p95_ms={p95:.3f} p99_ms={percentile(times, .99):.3f}"
          f" p95_overhead_ms={overhead:.3f} client_peak_rss={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}")
    return not errors and throughput >= float(floor["requests_per_second"]) and overhead <= float(floor["p95_overhead_ms"])


async def main() -> int:
    config = os.getenv("GATEWAY_LOAD_CONFIG")
    if not config:
        print("GATEWAY_LOAD_CONFIG is required for the isolated reference deployment")
        return 2
    try:
        cfg = json.loads(Path(config).read_text())
        print(f"system={platform.system()} cpu_count={os.cpu_count()} tenant_shape={cfg['tenant_shape']} profile={cfg['profile']}")
        async with httpx.AsyncClient(base_url=cfg["url"], trust_env=False, timeout=75) as client:
            results = [await measure(client, cfg, route) for route in ("chat", "mcp")]
    except (OSError, ValueError, KeyError, TypeError):
        print("Gateway benchmark configuration or deployment is invalid")
        return 2
    return int(not all(results))


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
