"""Create/update and publish the Fabric data agents defined in fabric/data_agents/*.yaml (same workspace as the
lakehouse).

Flow:
0. Refresh the lakehouse SQL endpoint metadata so freshly ingested tables are visible to the data agents.
Per agent:
1. Create the DataAgent item if missing (recreate it when its datasource was attached before all tables existed).
2. Attach the lakehouse via the public staging datasource API so Fabric generates the canonical element tree.
3. Select the configured tables, add descriptions, instructions and few-shots, and write both the draft and
   published stages with updateDefinition (= publish).

Usage: python scripts/03_deploy_data_agents.py [sales customer ...]
"""
import base64
import json
import sys
import time
import uuid

import yaml

from fabric_api import ROOT, azd_get, azd_set, call, find_item, part

ws_id = azd_get("FABRIC_WORKSPACE_ID")
lh_id = azd_get("FABRIC_LAKEHOUSE_ID")


def get_parts(agent_id):
    d = call("POST", f"/workspaces/{ws_id}/items/{agent_id}/getDefinition")
    return {p["path"]: base64.b64decode(p["payload"]).decode() for p in d["definition"]["parts"]}


def draft_datasource(agent_id):
    for path, content in get_parts(agent_id).items():
        if path.startswith("Files/Config/draft/") and path.endswith("/datasource.json"):
            ds = json.loads(content)
            if ds.get("artifactId") == lh_id:
                return path.split("/")[3], ds
    return None, None


def ensure_datasource(agent_id):
    folder, ds = draft_datasource(agent_id)
    if ds and ds.get("elements"):
        return folder, ds
    call("POST", f"/workspaces/{ws_id}/dataAgents/{agent_id}/staging/datasources",
         {"type": "LakehouseTables",
          "lakehouseReference": {"referenceType": "ById", "itemId": lh_id, "workspaceId": ws_id}},
         ok=(200, 201, 202, 409))
    folder, ds = draft_datasource(agent_id)
    if not ds:
        raise RuntimeError("Lakehouse datasource was not attached")
    return folder, ds


def apply_selection(elements, tables):
    """Select only configured tables (with descriptions); returns the set of tables found."""
    found = set()
    for el in elements:
        if el["type"] == "lakehouse_tables.table":
            name = el["display_name"]
            el["is_selected"] = name in tables
            if name in tables:
                el["description"] = tables[name]
                found.add(name)
        found |= apply_selection(el.get("children") or [], tables)
    return found


def refresh_sql_endpoint():
    lh = call("GET", f"/workspaces/{ws_id}/lakehouses/{lh_id}")
    sql_id = lh["properties"]["sqlEndpointProperties"]["id"]
    call("POST", f"/workspaces/{ws_id}/sqlEndpoints/{sql_id}/refreshMetadata", {})
    print("Refreshed the lakehouse SQL endpoint metadata")


def deploy(cfg, attempts=4):
    for attempt in range(attempts):
        agent = find_item(ws_id, cfg["name"], "DataAgent")
        if not agent:
            call("POST", f"/workspaces/{ws_id}/items",
                 {"displayName": cfg["name"], "type": "DataAgent", "description": cfg["description"]})
            agent = find_item(ws_id, cfg["name"], "DataAgent")
            print(f"Created {cfg['name']} ({agent['id']})")
        folder, ds = ensure_datasource(agent["id"])
        found = apply_selection(ds["elements"], cfg["tables"])
        missing = set(cfg["tables"]) - found
        if not missing:
            break
        if attempt == attempts - 1:
            raise RuntimeError(f"{cfg['name']}: tables not found in lakehouse: {missing}")
        # The datasource element tree is captured when it is attached; recreate the agent once the tables are visible.
        print(f"{cfg['name']}: tables not visible yet ({', '.join(sorted(missing))}); recreating in 60 s")
        call("DELETE", f"/workspaces/{ws_id}/items/{agent['id']}")
        time.sleep(60)
    ds["dataSourceInstructions"] = cfg["datasource_instructions"]
    ds["userDescription"] = "AdventureWorksDW star schema (sales, customers, products, inventory)"

    fewshots = {"$schema": "1.0.0", "fewShots": [
        {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{cfg['name']}/{fs['question']}")),
         "question": fs["question"], "query": fs["query"].strip()} for fs in cfg.get("fewshots", [])]}
    stage = {"$schema": "1.0.0", "aiInstructions": cfg["instructions"]}

    parts = [part("Files/Config/data_agent.json", {"$schema": "2.1.0"})]
    for stage_name in ("draft", "published"):
        parts += [part(f"Files/Config/{stage_name}/stage_config.json", stage),
                  part(f"Files/Config/{stage_name}/{folder}/datasource.json", ds),
                  part(f"Files/Config/{stage_name}/{folder}/fewshots.json", fewshots)]
    parts.append(part("Files/Config/publish_info.json", {"$schema": "1.0.0", "description": cfg["description"]}))

    call("POST", f"/workspaces/{ws_id}/items/{agent['id']}/updateDefinition", {"definition": {"parts": parts}})
    print(f"Published {cfg['name']} ({agent['id']}) with {len(found)} tables, {len(fewshots['fewShots'])} few-shots")
    return agent["id"]


if __name__ == "__main__":
    only = set(sys.argv[1:])
    refresh_sql_endpoint()
    for f in sorted((ROOT / "fabric" / "data_agents").glob("*.yaml")):
        if only and f.stem not in only:
            continue
        agent_id = deploy(yaml.safe_load(f.read_text()))
        azd_set(f"FABRIC_DATA_AGENT_{f.stem.upper()}_ID", agent_id)
