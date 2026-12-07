#!/usr/bin/env sh
# azd postprovision hook: set up Fabric and Foundry on top of the provisioned resources (all steps are idempotent).
set -eu
cd "$(dirname "$0")/.."
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3
scripts/capacity.sh resume
$PY scripts/01_setup_fabric.py
$PY scripts/02_ingest_data.py
$PY scripts/03_deploy_data_agents.py
$PY scripts/04_setup_foundry.py
