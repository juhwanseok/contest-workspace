"""Reproduce an actual working-document audit over the loopback MCP transport."""

import asyncio
from contextlib import asynccontextmanager
from copy import deepcopy
from hashlib import sha256
from importlib.metadata import version
import json
import logging
from pathlib import Path
import socket

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import uvicorn

from .server import mcp


TOOL = "audit_report_metrics"
REPEATS = 10
CONTEST = Path(__file__).resolve().parents[2]


async def mcp_call(address: str, inputs: dict) -> dict:
    async with streamable_http_client(address) as (reader, writer, _):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            tools = await session.list_tools()
            if TOOL not in {tool.name for tool in tools.tools}:
                raise RuntimeError("The audit tool was not discovered")
            response = await session.call_tool(TOOL, inputs)
            if response.isError or response.structuredContent is None:
                raise RuntimeError("The tool did not return structured audit results")
            return response.structuredContent


async def wait_for_server(server: uvicorn.Server) -> None:
    while not server.started:
        await asyncio.sleep(0.01)


@asynccontextmanager
async def loopback_endpoint():
    """Start and stop the real MCP app on an ephemeral local port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        config = uvicorn.Config(mcp.streamable_http_app(), log_level="warning")
        server = uvicorn.Server(config)
        serving = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            await asyncio.wait_for(wait_for_server(server), timeout=10)
            async with asyncio.timeout(30):
                yield f"http://127.0.0.1:{port}/mcp"
        finally:
            server.should_exit = True
            await asyncio.wait_for(serving, timeout=10)


async def demonstrate() -> dict:
    report = (CONTEST / "02_제출물" / "ShopPulse_MCP_기획서_초안.md").read_text(encoding="utf-8-sig")
    csv_text = (CONTEST / "실험" / "results" / "benchmark_per_store.csv").read_text(encoding="utf-8-sig")
    far_claim = "**10.0%** ("
    claims = [
        {
            "quote": "30개 점포×90일 벤치마크",
            "value": "30",
            "metric": "count",
            "unit": "number",
            "decimals": 0,
        },
        {
            "quote": far_claim,
            "value": "10.0",
            "metric": "ratio",
            "unit": "percent",
            "decimals": 1,
            "filters": {"shoppulse_detected": "True"},
            "denominator_filters": {"true_fault_type": "normal"},
        },
    ]

    genuine = {"report": report, "csv_text": csv_text, "claims": claims}
    stale = deepcopy(genuine)
    if report.count(far_claim) != 1:
        raise ValueError("Expected one default FAR claim in the source")
    stale["report"] = report.replace(far_claim, "**11.0%** (", 1)
    stale["claims"][1].update(quote="**11.0%** (", value="11.0")
    ambiguous = deepcopy(genuine)
    del ambiguous["claims"][1]["denominator_filters"]

    async with loopback_endpoint() as address:
        normal = await mcp_call(address, genuine)
        wrong = await mcp_call(address, stale)
        unclear = await mcp_call(address, ambiguous)
        repeats = [await mcp_call(address, genuine) for _ in range(REPEATS)]

    assert [item["status"] for item in normal["results"]] == ["match", "match"]
    assert normal["results"][0]["selected_rows"] == 30
    assert normal["results"][1]["selected_rows"] == 1
    assert normal["results"][1]["denominator_rows"] == 10
    assert wrong["results"][1]["status"] == "mismatch"
    assert unclear["results"][1]["status"] == "needs_review"
    assert all(item == normal for item in repeats)
    result_bytes = json.dumps(normal, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return {
        "transport": "local Streamable HTTP, separate MCP session per call",
        "sdk_version": version("mcp"),
        "source": {
            "report": "02_제출물/ShopPulse_MCP_기획서_초안.md",
            "csv": "실험/results/benchmark_per_store.csv",
            "data_kind": "original output of the ShopPulse synthetic benchmark",
        },
        "genuine": normal,
        "controlled_mismatch": wrong["results"][1],
        "unconfirmed_denominator": unclear["results"][1],
        "repeat_sessions": REPEATS,
        "identical_results": len(repeats),
        "genuine_result_sha256": sha256(result_bytes).hexdigest(),
    }


if __name__ == "__main__":
    logging.getLogger("mcp").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    print(json.dumps(asyncio.run(demonstrate()), ensure_ascii=False, indent=2))
