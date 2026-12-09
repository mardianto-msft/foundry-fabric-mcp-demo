"""Wait until the Foundry specialists can read the Fabric data agents (new workspace permissions take minutes to apply).

Asks the sales specialist a small question every 60 s until its Fabric tool call succeeds. Run by the postprovision
hook; safe to re-run (returns on the first successful call).

Usage: python scripts/wait_for_fabric_access.py [timeout-minutes]
"""
import sys
import time

from azure.ai.projects import AIProjectClient
from azure.identity import AzureCliCredential

from fabric_api import azd_get

AGENT = "sales-specialist"
QUESTION = "What was total revenue in 2013? Answer with one number."
timeout = float(sys.argv[1]) if len(sys.argv) > 1 else 20
deadline = time.monotonic() + timeout * 60


def try_once(client) -> tuple[bool, str]:
    response = client.get_openai_client().responses.create(
        input=QUESTION, extra_body={"agent_reference": {"type": "agent_reference", "name": AGENT}}, timeout=300)
    calls = [item for item in response.output if item.type == "mcp_call"]
    text = response.output_text or ""
    ok = bool(calls) and not any(c.error for c in calls) and "unavailable" not in text.lower()
    return ok, text.strip().replace("\n", " ")[:120]


with AIProjectClient(endpoint=azd_get("FOUNDRY_PROJECT_ENDPOINT"), credential=AzureCliCredential()) as client:
    attempt = 0
    while True:
        attempt += 1
        try:
            ok, detail = try_once(client)
        except Exception as e:  # transient service errors while resources settle
            ok, detail = False, f"{type(e).__name__}: {e}"[:120]
        if ok:
            print(f"Fabric data access is ready ({AGENT}: {detail})")
            break
        if time.monotonic() >= deadline:
            raise SystemExit(f"Fabric data access is still not ready after {timeout:.0f} minutes ({detail}). "
                             "Check the Fabric tenant setting 'Service principals can call Fabric public APIs', then re-run "
                             "this script or 'azd provision'.")
        print(f"  waiting for Fabric permissions to apply (attempt {attempt}: {detail})")
        time.sleep(60)
