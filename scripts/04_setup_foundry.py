"""Connect the Foundry project to the Fabric data agents and create the Foundry prompt agents (idempotent).

1. Make the Foundry project's system-assigned managed identity a Viewer of the Fabric workspace, so every specialist
   reads all data agents as that one identity (shared access for all Claude users; no per-user identity).
2. For each data agent, PUT a RemoteTool project connection `fabricmcp-<name>` with authType ProjectManagedIdentity
   whose target is the data agent's MCP endpoint.
3. Create a new version of each agent in foundry/agents/*.yaml: specialists get the Fabric IQ tool on their
   connection; the synthesizer has no tools.

New Fabric permissions can take ~10 minutes to apply; until then the specialists report the data source as unavailable.
Usage: python scripts/04_setup_foundry.py [agent-name ...]
"""
import sys

import requests
import yaml
from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import FabricIQPreviewTool, PromptAgentDefinition
from azure.identity import AzureCliCredential

from fabric_api import ROOT, azd_get, call, list_all

cred = AzureCliCredential()
project_id = azd_get("AZURE_AI_PROJECT_ID")
project_mi = azd_get("AZURE_AI_PROJECT_PRINCIPAL_ID")
endpoint = azd_get("FOUNDRY_PROJECT_ENDPOINT")
model = azd_get("GPT_DEPLOYMENT", "gpt-6-luna")
ws_id = azd_get("FABRIC_WORKSPACE_ID")


def ensure_workspace_viewer():
    current = {ra["principal"]["id"]: ra["role"] for ra in list_all(f"/workspaces/{ws_id}/roleAssignments")}
    if project_mi in current:
        print(f"Project identity already has workspace role {current[project_mi]}")
        return
    call("POST", f"/workspaces/{ws_id}/roleAssignments",
         {"principal": {"id": project_mi, "type": "ServicePrincipal"}, "role": "Viewer"})
    print("Project identity -> Viewer on the Fabric workspace (allow ~10 min to apply)")


def ensure_connection(name, target):
    url = f"https://management.azure.com{project_id}/connections/{name}?api-version=2025-10-01-preview"
    token = cred.get_token("https://management.azure.com/.default").token
    r = requests.put(url, headers={"Authorization": f"Bearer {token}"}, json={"properties": {
        "category": "RemoteTool",
        "authType": "ProjectManagedIdentity",
        "target": target,
        "audience": "https://analysis.windows.net/powerbi/api",
        "isSharedToAll": True,
        "metadata": {"type": "fabric_iq", "source": "foundry-fabric-claude-demo"},
    }})
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Connection {name} failed: {r.status_code} {r.text}")
    return r.json()["id"]


ensure_workspace_viewer()
only = set(sys.argv[1:])
with AIProjectClient(endpoint=endpoint, credential=cred) as client:
    for f in sorted((ROOT / "foundry" / "agents").glob("*.yaml")):
        cfg = yaml.safe_load(f.read_text())
        if only and cfg["name"] not in only:
            continue
        kwargs = {"model": model, "instructions": cfg["instructions"]}
        note = "no tools"
        if cfg.get("data_agent"):
            da = cfg["data_agent"]
            agent_id = azd_get(f"FABRIC_DATA_AGENT_{da.upper()}_ID")
            if not agent_id:
                raise SystemExit(f"FABRIC_DATA_AGENT_{da.upper()}_ID not set; run 03_deploy_data_agents.py first.")
            target = f"https://api.fabric.microsoft.com/v1/mcp/workspaces/{ws_id}/dataagents/{agent_id}/agent"
            conn_id = ensure_connection(f"fabricmcp-{da}", target)
            kwargs["tools"] = [FabricIQPreviewTool(project_connection_id=conn_id, server_label=f"fabric-{da}-agent",
                                                   require_approval="never")]
            note = f"connection fabricmcp-{da}"
        agent = client.agents.create_version(agent_name=cfg["name"], description=cfg["description"],
                                             definition=PromptAgentDefinition(**kwargs))
        print(f"{cfg['name']}: version {agent.version} ({note})")
