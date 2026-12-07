#!/usr/bin/env bash
# azd postdeploy hook (runs after `azd deploy` and `azd up`): print what is needed to connect Claude.
set -euo pipefail
cd "$(dirname "$0")/.."

val() { azd env get-values 2>/dev/null | sed -n "s/^$1=\"\(.*\)\"$/\1/p"; }
# azd passes the environment values to hooks as environment variables; fall back to reading them for manual runs.
MCP_URL="${MCP_URL:-$(val MCP_URL)}"
MCP_API_KEY="${MCP_API_KEY:-$(val MCP_API_KEY)}"
if [[ -z "$MCP_URL" || -z "$MCP_API_KEY" ]]; then
  echo "MCP_URL or MCP_API_KEY is not set in the azd environment; run 'azd provision' first." >&2
  exit 0
fi
HEALTH="$(curl -s -m 15 "${MCP_URL%/mcp}/health" 2>/dev/null || true)"
[[ "$HEALTH" == *'"ok"'* ]] && STATUS="running" || STATUS="starting (check again in a minute)"

B=$'\033[1m'; G=$'\033[32m'; Y=$'\033[33m'; R=$'\033[0m'
cat <<MSG

${G}${B}Adventure Works MCP server is deployed${R} (status: ${STATUS})

${B}Connect Claude${R} (claude.ai, Claude Desktop or Cowork)
  1. Customize -> Connectors -> + Add -> Add custom connector
  2. Server URL (paste the whole line):

     ${MCP_URL}?key=${MCP_API_KEY}

  3. Keep "No sign-in", leave "Add extra header" empty, click Add.
  4. In a new chat: + -> Connectors -> enable "Adventure Works analytics", then ask:
     "Which 3 bikes generated the most revenue in 2013, and do we have enough stock of them?"

${Y}The URL contains the API key: share it only with people who should have access.${R}
Test from here:  .venv/bin/python scripts/smoke_test.py
Pause Fabric billing when idle:  scripts/capacity.sh pause

MSG
