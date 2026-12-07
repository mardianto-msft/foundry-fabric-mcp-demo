"""Delete this demo's Fabric workspace (lakehouse, notebook, data agents). Run before `azd down`, which only removes
Azure resources (including the Fabric capacity) and would leave the workspace orphaned.

Usage: python scripts/delete_fabric_workspace.py --yes
"""
import sys

from fabric_api import azd_get, call

if "--yes" not in sys.argv:
    raise SystemExit("This deletes the Fabric workspace and all its items. Re-run with --yes to confirm.")
ws_id = azd_get("FABRIC_WORKSPACE_ID")
if not ws_id:
    raise SystemExit("FABRIC_WORKSPACE_ID not set; nothing to delete.")
call("DELETE", f"/workspaces/{ws_id}", ok=(200, 204))
print(f"Deleted Fabric workspace {azd_get('FABRIC_WORKSPACE_NAME')} ({ws_id})")
