"""Delete this demo's Fabric workspace (lakehouse, notebook, data agents). `azd down` runs it through the predown hook
(scripts/predown.sh); `azd down` itself only removes Azure resources (including the Fabric capacity) and would leave
the workspace orphaned. Safe to run again: a workspace that is already gone is reported, not treated as an error.

Usage: python scripts/delete_fabric_workspace.py --yes
"""
import sys

from fabric_api import azd_get, call

if "--yes" not in sys.argv:
    raise SystemExit("This deletes the Fabric workspace and all its items. Re-run with --yes to confirm.")
ws_id = azd_get("FABRIC_WORKSPACE_ID")
if not ws_id:
    raise SystemExit("FABRIC_WORKSPACE_ID not set; nothing to delete.")
try:
    call("DELETE", f"/workspaces/{ws_id}", ok=(200, 204))
except RuntimeError as e:
    if "-> 404" not in str(e):
        raise
    print(f"Fabric workspace {ws_id} no longer exists.")
else:
    print(f"Deleted Fabric workspace {azd_get('FABRIC_WORKSPACE_NAME')} ({ws_id})")
