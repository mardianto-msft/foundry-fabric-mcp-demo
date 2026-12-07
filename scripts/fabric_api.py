"""Minimal Microsoft Fabric REST helper (auth via Azure CLI) and azd environment access."""
import base64
import json
import os
import pathlib
import subprocess
import time

import requests
from azure.identity import AzureCliCredential

FABRIC_API = "https://api.fabric.microsoft.com/v1"
ROOT = pathlib.Path(__file__).resolve().parents[1]
_cred = AzureCliCredential()


def _headers():
    token = _cred.get_token("https://api.fabric.microsoft.com/.default").token
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _wait_lro(resp):
    """Poll a Fabric long-running operation until it finishes; return the final result JSON (if any)."""
    location = resp.headers.get("Location")
    op_id = resp.headers.get("x-ms-operation-id")
    if not location and not op_id:
        return None
    status_url = location or f"{FABRIC_API}/operations/{op_id}"
    while True:
        time.sleep(min(int(resp.headers.get("Retry-After", 3)), 3))
        resp = requests.get(status_url, headers=_headers())
        resp.raise_for_status()
        body = resp.json() if resp.content else {}
        status = body.get("status")
        if status in ("Succeeded", "Completed"):
            if op_id or "/operations/" in status_url:
                res = requests.get(status_url.rstrip("/") + "/result", headers=_headers())
                return res.json() if res.ok and res.content else body
            return body
        if status in ("Failed", "Cancelled", "Canceled"):
            raise RuntimeError(f"Operation failed: {json.dumps(body, indent=2)}")


def call(method, path, body=None, ok=(200, 201, 202), retries=6):
    url = path if path.startswith("http") else f"{FABRIC_API}{path}"
    for attempt in range(retries):
        resp = requests.request(method, url, headers=_headers(), json=body)
        if resp.status_code == 429 or (resp.status_code >= 500 and attempt < retries - 1):
            time.sleep(int(resp.headers.get("Retry-After", 10)))
            continue
        if resp.status_code == 409 and '"isRetriable":true' in resp.text and attempt < retries - 1:
            print(f"  retriable conflict ({resp.json().get('errorCode')}), waiting 60s...")
            time.sleep(60)
            continue
        break
    if resp.status_code not in ok:
        raise RuntimeError(f"{method} {url} -> {resp.status_code}: {resp.text}")
    if resp.status_code == 202:
        return _wait_lro(resp)
    return resp.json() if resp.content else None


def list_all(path):
    items, url = [], f"{FABRIC_API}{path}"
    while url:
        data = call("GET", url)
        items.extend(data.get("value", []))
        url = data.get("continuationUri")
    return items


def find_item(workspace_id, display_name, item_type):
    for it in list_all(f"/workspaces/{workspace_id}/items?type={item_type}"):
        if it["displayName"] == display_name:
            return it
    return None


def b64(content):
    if isinstance(content, (dict, list)):
        content = json.dumps(content, indent=2)
    if isinstance(content, str):
        content = content.encode("utf-8")
    return base64.b64encode(content).decode("ascii")


def part(path, content):
    return {"path": path, "payload": b64(content), "payloadType": "InlineBase64"}


def azd_get(name, default=None):
    if os.environ.get(name):
        return os.environ[name]
    try:
        out = subprocess.run(["azd", "env", "get-value", name], cwd=ROOT, capture_output=True, text=True, check=True)
        return out.stdout.strip() or default
    except subprocess.CalledProcessError:
        return default


def azd_set(name, value):
    subprocess.run(["azd", "env", "set", name, value], cwd=ROOT, capture_output=True, check=True)
    os.environ[name] = value
