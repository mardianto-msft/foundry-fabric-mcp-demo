"""Create (idempotently) the Fabric workspace on this project's capacity and the AdventureWorks lakehouse.

One workspace holds the lakehouse, the ingestion notebook and all four data agents.
"""
from fabric_api import azd_get, azd_set, call, find_item, list_all

WORKSPACE_NAME = azd_get("FABRIC_WORKSPACE_NAME", "foundry-fabric-claude-demo")
LAKEHOUSE_NAME = azd_get("FABRIC_LAKEHOUSE_NAME", "lh_adventureworks")
CAPACITY_NAME = azd_get("FABRIC_CAPACITY_NAME")

capacity = next((c for c in list_all("/capacities") if c["displayName"] == CAPACITY_NAME), None)
if not capacity:
    raise SystemExit(f"Capacity '{CAPACITY_NAME}' not visible in Fabric. Is it resumed and are you a capacity admin?")
if capacity["state"] != "Active":
    raise SystemExit(f"Capacity '{CAPACITY_NAME}' is {capacity['state']}; resume it first (scripts/capacity.sh resume).")

ws = next((w for w in list_all("/workspaces") if w["displayName"] == WORKSPACE_NAME), None)
if not ws:
    ws = call("POST", "/workspaces", {"displayName": WORKSPACE_NAME, "capacityId": capacity["id"],
                                      "description": "Adventure Works data agents for the Claude MCP demo"})
    print(f"Created workspace {WORKSPACE_NAME} ({ws['id']})")
else:
    call("POST", f"/workspaces/{ws['id']}/assignToCapacity", {"capacityId": capacity["id"]})
    print(f"Workspace exists: {WORKSPACE_NAME} ({ws['id']})")

lh = find_item(ws["id"], LAKEHOUSE_NAME, "Lakehouse")
if not lh:
    lh = call("POST", f"/workspaces/{ws['id']}/lakehouses",
              {"displayName": LAKEHOUSE_NAME, "description": "AdventureWorksDW star schema (sales + inventory)"})
    print(f"Created lakehouse {LAKEHOUSE_NAME} ({lh['id']})")
else:
    print(f"Lakehouse exists: {LAKEHOUSE_NAME} ({lh['id']})")

azd_set("FABRIC_WORKSPACE_NAME", WORKSPACE_NAME)
azd_set("FABRIC_WORKSPACE_ID", ws["id"])
azd_set("FABRIC_LAKEHOUSE_NAME", LAKEHOUSE_NAME)
azd_set("FABRIC_LAKEHOUSE_ID", lh["id"])
