"""Invoke one Foundry agent (e.g. a specialist) by name; print its Fabric tool calls and the answer.

Usage: python scripts/invoke_agent.py <agent-name> "question" [--raw]
  --raw  also print the arguments and raw output of each Fabric data agent call
"""
import sys

from azure.ai.projects import AIProjectClient
from azure.identity import AzureCliCredential

from fabric_api import azd_get

args = [a for a in sys.argv[1:] if a != "--raw"]
raw = "--raw" in sys.argv
agent_name, question = args[0], args[1]
with AIProjectClient(endpoint=azd_get("FOUNDRY_PROJECT_ENDPOINT"), credential=AzureCliCredential()) as client:
    response = client.get_openai_client().responses.create(
        input=question, extra_body={"agent_reference": {"type": "agent_reference", "name": agent_name}}, timeout=900)
    for item in response.output:
        if item.type == "mcp_call":
            print(f"[mcp_call] {item.name} error={item.error}")
            if raw:
                print(f"  args: {item.arguments}\n  output: {(item.output or '')[:3000]}\n")
        elif item.type not in ("message", "reasoning"):
            print(f"[{item.type}] {getattr(item, 'server_label', '')}")
    print(response.output_text)
