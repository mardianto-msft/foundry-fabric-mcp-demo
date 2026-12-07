"""Settings from environment variables (container) with azd environment fallback (local runs)."""
import functools
import os
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]


@functools.cache
def _azd_values() -> dict[str, str]:
    try:
        out = subprocess.run(["azd", "env", "get-values"], cwd=ROOT, capture_output=True, text=True, timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return {}
    values = {}
    for line in out.stdout.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            values[key] = value.strip().strip('"')
    return values


def setting(name: str, default: str = "") -> str:
    return os.environ.get(name) or _azd_values().get(name) or default


def credential():
    """Managed identity in Azure Container Apps; Azure CLI login for local runs."""
    if setting("USE_AZURE_CLI_CREDENTIAL").lower() == "true" or not os.environ.get("AZURE_CLIENT_ID"):
        from azure.identity import AzureCliCredential
        return AzureCliCredential()
    from azure.identity import ManagedIdentityCredential
    return ManagedIdentityCredential(client_id=os.environ["AZURE_CLIENT_ID"])
