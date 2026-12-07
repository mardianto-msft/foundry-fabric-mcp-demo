#!/usr/bin/env bash
# Pause / resume / check the demo's Microsoft Fabric capacity (F-SKU billing stops while paused).
#
# Usage: scripts/capacity.sh [status|pause|resume]
#
# Reads AZURE_SUBSCRIPTION_ID, AZURE_RESOURCE_GROUP and FABRIC_CAPACITY_NAME from the azd environment
# (override any of them with environment variables).
#
# While paused: lakehouse, notebooks, Fabric data agents and therefore the Foundry specialists / workflow
# are unavailable. Data and item definitions are kept. Resume before demoing (takes ~1 minute).
set -euo pipefail

cd "$(dirname "$0")/.."
ACTION="${1:-status}"
API="2023-11-01"

azd_value() { azd env get-value "$1" 2>/dev/null || true; }
SUB="${AZURE_SUBSCRIPTION_ID:-$(azd_value AZURE_SUBSCRIPTION_ID)}"
RG="${AZURE_RESOURCE_GROUP:-$(azd_value AZURE_RESOURCE_GROUP)}"
CAP="${FABRIC_CAPACITY_NAME:-$(azd_value FABRIC_CAPACITY_NAME)}"

if [[ -z "$SUB" || -z "$RG" || -z "$CAP" ]]; then
  echo "Missing AZURE_SUBSCRIPTION_ID, AZURE_RESOURCE_GROUP or FABRIC_CAPACITY_NAME (run 'azd provision' first)." >&2
  exit 1
fi

ID="/subscriptions/$SUB/resourceGroups/$RG/providers/Microsoft.Fabric/capacities/$CAP"

state() { az rest --method get --url "https://management.azure.com$ID?api-version=$API" --query properties.state -o tsv; }

wait_for() {
  local target="$1" s
  for _ in $(seq 1 60); do
    s="$(state)"
    [[ "$s" == "$target" ]] && { echo "Capacity $CAP is $s"; return 0; }
    echo "  ...$s"
    sleep 10
  done
  echo "Timed out waiting for $target (current: $s)" >&2
  return 1
}

case "$ACTION" in
  status)
    sku="$(az rest --method get --url "https://management.azure.com$ID?api-version=$API" --query sku.name -o tsv)"
    echo "Capacity $CAP ($sku) is $(state)"
    ;;
  pause|suspend)
    s="$(state)"
    if [[ "$s" == "Paused" ]]; then echo "Capacity $CAP is already Paused"; exit 0; fi
    echo "Pausing $CAP (was $s)..."
    az rest --method post --url "https://management.azure.com$ID/suspend?api-version=$API" >/dev/null
    wait_for Paused
    ;;
  resume)
    s="$(state)"
    if [[ "$s" == "Active" ]]; then echo "Capacity $CAP is already Active"; exit 0; fi
    echo "Resuming $CAP (was $s)..."
    az rest --method post --url "https://management.azure.com$ID/resume?api-version=$API" >/dev/null
    wait_for Active
    ;;
  *)
    echo "Usage: $0 [status|pause|resume]" >&2
    exit 2
    ;;
esac
