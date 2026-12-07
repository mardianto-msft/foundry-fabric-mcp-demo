"""Deploy the ingestion notebook to the Fabric workspace and run it (idempotent).

Skips the run when the lakehouse already has the tables, unless --force is given; --no-run only deploys.
"""
import pathlib
import sys
import time

import requests

from fabric_api import FABRIC_API, _headers, azd_get, call, find_item, part

ROOT = pathlib.Path(__file__).resolve().parents[1]
NB_NAME = "nb_ingest_adventureworks"
ws_id = azd_get("FABRIC_WORKSPACE_ID")
lh_id = azd_get("FABRIC_LAKEHOUSE_ID")
lh_name = azd_get("FABRIC_LAKEHOUSE_NAME")

src = (ROOT / "fabric" / "notebooks" / f"{NB_NAME}.py").read_text()
src = src.replace("{{LAKEHOUSE_ID}}", lh_id).replace("{{LAKEHOUSE_NAME}}", lh_name).replace("{{WORKSPACE_ID}}", ws_id)
definition = {"format": "fabricGitSource", "parts": [part("notebook-content.py", src)]}

nb = find_item(ws_id, NB_NAME, "Notebook")
if nb:
    call("POST", f"/workspaces/{ws_id}/notebooks/{nb['id']}/updateDefinition", {"definition": definition})
    print(f"Updated notebook {NB_NAME} ({nb['id']})")
else:
    call("POST", f"/workspaces/{ws_id}/notebooks", {"displayName": NB_NAME, "definition": definition,
                                                     "description": "Ingest AdventureWorksDW into star schema"})
    nb = find_item(ws_id, NB_NAME, "Notebook")
    print(f"Created notebook {NB_NAME} ({nb['id']})")

if "--no-run" in sys.argv:
    sys.exit(0)
tables = {t["name"] for t in requests.get(f"{FABRIC_API}/workspaces/{ws_id}/lakehouses/{lh_id}/tables",
                                          headers=_headers()).json().get("data", [])}
if "--force" not in sys.argv and {"fact_internet_sales", "agg_inventory_status"} <= tables:
    print(f"Lakehouse already has {len(tables)} tables; skipping the notebook run (use --force to re-ingest)")
    sys.exit(0)

resp = requests.post(f"{FABRIC_API}/workspaces/{ws_id}/items/{nb['id']}/jobs/instances?jobType=RunNotebook",
                     headers=_headers(), json={})
if resp.status_code != 202:
    raise SystemExit(f"Failed to start notebook: {resp.status_code} {resp.text}")
job_url = resp.headers["Location"]
print(f"Notebook job started: {job_url}")
start = time.time()
while True:
    time.sleep(20)
    job = requests.get(job_url, headers=_headers()).json()
    status = job.get("status")
    print(f"  [{int(time.time() - start)}s] {status}")
    if status in ("Completed", "Failed", "Cancelled", "Deduped"):
        break
if status != "Completed":
    raise SystemExit(f"Notebook run {status}: {job.get('failureReason')}")
print("Notebook run completed")
