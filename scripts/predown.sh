#!/usr/bin/env bash
# azd predown hook: delete the Fabric workspace (lakehouse, notebook, data agents) before `azd down` removes the
# Fabric capacity; Fabric items are not Azure resources, so `azd down` alone would leave the workspace orphaned.
#
# This hook runs BEFORE azd's own "delete resources?" confirmation, so it asks separately:
# - interactive terminal: prompts y/N
# - non-interactive (CI): deletes only when DELETE_FABRIC_WORKSPACE=true, otherwise skips with a warning
set -euo pipefail
cd "$(dirname "$0")/.."

val() { azd env get-values 2>/dev/null | sed -n "s/^$1=\"\(.*\)\"$/\1/p"; }
WS_ID="$(val FABRIC_WORKSPACE_ID)"
WS_NAME="$(val FABRIC_WORKSPACE_NAME)"
if [[ -z "$WS_ID" ]]; then
  echo "No Fabric workspace recorded in the azd environment; nothing to delete."
  exit 0
fi

if [[ "${DELETE_FABRIC_WORKSPACE:-}" == "true" ]]; then
  :
elif [[ -t 0 ]]; then
  read -r -p "Delete Fabric workspace '$WS_NAME' ($WS_ID) with its lakehouse and data agents? [y/N] " answer
  if [[ ! "$answer" =~ ^[Yy] ]]; then
    echo "Keeping the Fabric workspace. Delete it later with: python scripts/delete_fabric_workspace.py --yes"
    exit 0
  fi
else
  echo "WARNING: not deleting Fabric workspace '$WS_NAME' (non-interactive run)."
  echo "         Set DELETE_FABRIC_WORKSPACE=true to delete it, or run: python scripts/delete_fabric_workspace.py --yes"
  exit 0
fi

PY=.venv/bin/python
[[ -x "$PY" ]] || PY=python3
# Items on a paused capacity are not accessible; resume it if it still exists.
scripts/capacity.sh resume || echo "Capacity not available; trying to delete the workspace anyway."
$PY scripts/delete_fabric_workspace.py --yes
