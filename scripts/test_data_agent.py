"""Ask a published Fabric data agent a question through its MCP endpoint (same endpoint Foundry's Fabric IQ uses),
as the current Azure CLI login.

Usage: python scripts/test_data_agent.py <sales|inventory|customer|product> "question"
"""
import json
import sys

import requests

from fabric_api import _headers, azd_get

args = sys.argv[1:]
agent, question = args[0], args[1]
ws_id = azd_get("FABRIC_WORKSPACE_ID")
agent_id = azd_get(f"FABRIC_DATA_AGENT_{agent.upper()}_ID")
url = f"https://api.fabric.microsoft.com/v1/mcp/workspaces/{ws_id}/dataagents/{agent_id}/agent"


def rpc(method, params=None, rid=1, session=None):
    h = _headers() | {"Accept": "application/json, text/event-stream"}
    if session:
        h["Mcp-Session-Id"] = session
    body = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if rid is not None:
        body["id"] = rid
    r = requests.post(url, headers=h, json=body, timeout=600)
    if not r.ok:
        raise SystemExit(f"{method} -> HTTP {r.status_code}: {r.text[:500]}")
    text = r.text
    if "text/event-stream" in r.headers.get("Content-Type", ""):
        data = [ln[5:].strip() for ln in text.splitlines() if ln.startswith("data:")]
        text = data[-1] if data else "{}"
    return (json.loads(text) if text.strip() else {}), r.headers.get("Mcp-Session-Id", session)


init, sid = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                               "clientInfo": {"name": "demo-test", "version": "1.0"}})
rpc("notifications/initialized", rid=None, session=sid)
tools, _ = rpc("tools/list", rid=2, session=sid)
if "error" in tools:
    raise SystemExit(f"Denied: {tools['error'].get('message')} (no access to {agent} data agent)")
tool = tools["result"]["tools"][0]
print(f"Tool: {tool['name']}  args: {list(tool.get('inputSchema', {}).get('properties', {}))}")
arg = next(iter(tool.get("inputSchema", {}).get("properties", {"userQuestion": None})))
res, _ = rpc("tools/call", {"name": tool["name"], "arguments": {arg: question}}, rid=3, session=sid)
for c in res.get("result", {}).get("content", []):
    print(c.get("text", c))
if "error" in res:
    print(res["error"])
