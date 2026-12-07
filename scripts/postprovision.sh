#!/usr/bin/env sh
# azd postprovision hook: set up Fabric and Foundry on top of the provisioned resources, then wait until the Foundry
# specialists can read the Fabric data agents. All steps are idempotent.
set -eu
cd "$(dirname "$0")/.."
if [ ! -x .venv/bin/python ]; then
  echo "Creating the Python environment (.venv) for the setup scripts..."
  python3 -m venv .venv
fi
.venv/bin/pip install -q --disable-pip-version-check -r requirements.txt
PY=.venv/bin/python
scripts/capacity.sh resume
$PY scripts/01_setup_fabric.py
$PY scripts/02_ingest_data.py
$PY scripts/03_deploy_data_agents.py
$PY scripts/04_setup_foundry.py
$PY scripts/wait_for_fabric_access.py
