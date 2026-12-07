"""Smoke-test the MCP server like Claude does: list tools, ask a question, poll get_answer until done.

Usage: python scripts/smoke_test.py [URL] ["question"]
  URL defaults to MCP_URL from the azd env (deployed app); use http://localhost:8000/mcp for a local server.
  The API key comes from MCP_API_KEY (environment or azd env); checks 401 without/with a wrong key, the
  ?key= URL form, then runs a question with the x-api-key header.
"""
import asyncio
import pathlib
import sys
import time

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from config import setting  # noqa: E402

DEFAULT_QUESTION = "Which 3 bikes generated the most revenue in 2013, and do we have enough stock of them?"


async def main(url, question):
    key = setting("MCP_API_KEY")
    for name, headers in (("no key", {}), ("wrong key", {"x-api-key": "wrong"})):
        status = httpx.post(url, headers=headers, json={}).status_code
        print(f"{name}: HTTP {status}")
        assert status == 401, f"expected 401 with {name}"
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "smoke", "version": "1"}}}
    status = httpx.post(f"{url}?key={key}", json=init, headers={"Accept": "application/json, text/event-stream"}).status_code
    print(f"key in URL (claude.ai connector style): HTTP {status}")
    assert status == 200, "expected 200 with ?key="
    async with httpx.AsyncClient(headers={"x-api-key": key}, timeout=120) as http:
        async with streamable_http_client(url, http_client=http) as (read, write, *_):
            async with ClientSession(read, write) as session:
                await session.initialize()
                print("tools:", [t.name for t in (await session.list_tools()).tools])
                start = time.time()
                job = (await session.call_tool("ask_adventureworks", {"question": question})).structured_content
                print("started:", job)
                seen = 0
                while True:
                    view = (await session.call_tool("get_answer", {"job_id": job["job_id"]})).structured_content
                    for step in view.get("steps", [])[seen:]:
                        print(f"  [{int(time.time() - start)}s] {step}")
                    seen = len(view.get("steps", []))
                    if view["status"] != "running":
                        break
                print(f"\nstatus: {view['status']} after {int(time.time() - start)}s\n")
                print(view.get("answer") or view.get("error"))
                if view.get("timings"):
                    print("\ntimings:", ", ".join(f"{t['step']} {t['seconds']}s" for t in view["timings"]))
                return view["status"] == "done"


if __name__ == "__main__":
    args = sys.argv[1:]
    url = args[0] if args else setting("MCP_URL")
    question = args[1] if len(args) > 1 else DEFAULT_QUESTION
    sys.exit(0 if asyncio.run(main(url, question)) else 1)
