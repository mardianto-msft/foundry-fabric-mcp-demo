#!/usr/bin/env sh
# Prepares the azd environment before provisioning (idempotent). Registered as the azd preup and preprovision hooks;
# preup matters because azd checks the Bicep parameters before preprovision hooks run.
# - generates MCP_API_KEY and sets FABRIC_CAPACITY_ADMIN / AZURE_PRINCIPAL_ID (signed-in user) when missing
# - after `azd down`, clears values that point at deleted resources (e.g. the last deployed image)
# - resumes a paused Fabric capacity (ARM cannot update a paused capacity)
set -eu
get() { azd env get-values 2>/dev/null | sed -n "s/^$1=\"\(.*\)\"$/\1/p"; }
has() { [ -n "$(get "$1")" ]; }

if ! has MCP_API_KEY; then
  azd env set MCP_API_KEY "$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')" >/dev/null
  echo "Generated MCP_API_KEY (stored only in the local azd environment and as a Container Apps secret)"
fi
if ! has FABRIC_CAPACITY_ADMIN; then
  azd env set FABRIC_CAPACITY_ADMIN "$(az ad signed-in-user show --query userPrincipalName -o tsv)" >/dev/null
fi
if ! has AZURE_PRINCIPAL_ID; then
  azd env set AZURE_PRINCIPAL_ID "$(az ad signed-in-user show --query id -o tsv)" >/dev/null
fi
echo "Fabric capacity admin: $(get FABRIC_CAPACITY_ADMIN)"

RG="rg-$(get AZURE_ENV_NAME)"
if [ "$(az group exists -n "$RG" -o tsv 2>/dev/null || echo false)" = "true" ]; then
  if has FABRIC_CAPACITY_NAME; then
    "$(dirname "$0")/capacity.sh" resume
  fi
else
  for key in SERVICE_MCP_IMAGE_NAME SERVICE_MCP_RESOURCE_EXISTS FABRIC_WORKSPACE_ID FABRIC_LAKEHOUSE_ID; do
    if has "$key"; then
      azd env set "$key" "" >/dev/null
      echo "Cleared $key (resource group $RG does not exist yet)"
    fi
  done
fi
