#!/usr/bin/env sh
# Creates the values the infra needs once per azd environment (MCP_API_KEY, FABRIC_CAPACITY_ADMIN).
# Registered as the azd preup and preprovision hooks. azd validates the Bicep parameters before preprovision hooks run,
# so a first `azd provision` (without `azd up`) needs this script run manually once.
set -eu
has() { azd env get-values 2>/dev/null | grep -q "^$1=\"..*\""; }
if ! has MCP_API_KEY; then
  azd env set MCP_API_KEY "$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')" >/dev/null
  echo "Generated MCP_API_KEY (stored only in the local azd environment and as a Container Apps secret)"
fi
if ! has FABRIC_CAPACITY_ADMIN; then
  azd env set FABRIC_CAPACITY_ADMIN "$(az ad signed-in-user show --query userPrincipalName -o tsv)" >/dev/null
fi
echo "Fabric capacity admin: $(azd env get-values | sed -n 's/^FABRIC_CAPACITY_ADMIN="\(.*\)"$/\1/p')"
# ARM cannot update a paused Fabric capacity ("Service is not ready to be updated"); resume it on re-provision.
if has FABRIC_CAPACITY_NAME; then
  "$(dirname "$0")/capacity.sh" resume
fi
