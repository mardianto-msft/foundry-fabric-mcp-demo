# Microsoft Foundry orchestration of Fabric data agents for Claude

*Sample: Adventure Works analytics in the Claude apps through a remote MCP server.*

This is a sample solution that shows how to build an **orchestration layer on Microsoft Foundry** that routes business
questions to downstream **Microsoft Fabric data agents**, and how to use it from the **Claude apps** (claude.ai on the
web, Claude Desktop and Cowork) through a **custom connector** (remote MCP server).

How the pieces fit:

- **Orchestration:** a **Microsoft Agent Framework (MAF)** workflow, packaged as a remote MCP server on Azure Container
  Apps, plans and runs each request. It uses models and agents hosted in **Microsoft Foundry**: the
  **Microsoft-Decision-1.1** model decides which domains a question needs, Foundry agents answer each part, and a
  Foundry agent writes the final answer.
- **Downstream data:** each Foundry specialist agent (sales, customer, product, inventory) calls one **Fabric data
  agent** through the Fabric IQ tool. The data agent turns the question into SQL over a Fabric lakehouse.
- **Chat front end:** the Claude app calls the MCP server's tools and shows the answer. Claude doesn't need to know
  about Foundry or Fabric.

Ask business questions about the fictitious bike company **Adventure Works Cycles** from **claude.ai, Claude Desktop
or Cowork**. A remote MCP server on Azure Container Apps runs an orchestrator that:

- routes the question with **Microsoft-Decision-1.1** (five yes/no checkpoints, ~0.3 s),
- asks the needed **Foundry specialist agents** (gpt-6-luna), each connected to a **Microsoft Fabric data agent**
  (sales, customer, product, inventory) through the Fabric IQ tool,
- has a **gpt-6-luna synthesizer** aggregate the findings into one executive answer.

The steps are a **Microsoft Agent Framework (MAF)** declarative workflow. **Every Claude user has the same access to
all four data agents**: the server and the Foundry agents use managed identities, not the end user's identity.

This project provisions all of its own Azure and Fabric resources.

> [!IMPORTANT]
> **Disclaimer:** This is a sample for demonstration and learning purposes. It is not an official Microsoft product,
> is not supported by Microsoft, and is not intended for production use as is. It uses the fictional Adventure Works
> sample data and gives every caller with the API key the same access, with no per-user sign-in. Review security,
> identity, data protection, cost and compliance requirements before adapting it to real data. Deploying it creates
> billable Azure and Microsoft Fabric resources; you are responsible for the costs and for removing them. Some services
> used here (for example Fabric data agents and Foundry tools) may be in preview and change without notice. The
> software is provided "as is", without warranty of any kind; see [LICENSE](LICENSE).

> Example: *"Which 3 bikes generated the most revenue in 2013, and do we have enough stock of them?"*
> -> router picks product + inventory -> product finds the top 3 bikes -> inventory checks stock **of those bikes** ->
> the synthesizer returns one table with a recommendation (about 1 minute).

## Getting Started

### Prerequisites

- **Azure:** on the subscription, **Owner**, or **Contributor** plus **User Access Administrator** (or Role Based
  Access Control Administrator). The deployment creates the resource group at subscription scope and assigns roles to
  you and to the managed identities. Quota in East US 2 for **gpt-6-luna** (GlobalStandard, 50K TPM) and
  **Microsoft-Decision-1.1** (GlobalStandard, 100).
- **Microsoft Entra ID:** no directory role, app registration, user or group is needed. The scripts only read your own
  profile (`az ad signed-in-user show`).
- **Microsoft Fabric:** you need no Fabric admin role (the deployment makes you capacity admin and workspace admin),
  but a Fabric administrator must enable these tenant settings (Admin portal -> Tenant settings; changes can take up
  to an hour to apply):

  | Tenant setting | Why |
  |---|---|
  | **Users can use Copilot and other features powered by Azure OpenAI** | Fabric data agents run on it |
  | **Service principals can call Fabric public APIs** (Developer settings), for the whole organization or a security group that contains the Foundry project's managed identity | The Foundry specialists call the data agents as that managed identity |
  | **Users can create Fabric items** and permission to create workspaces, for you | The setup scripts create the workspace, lakehouse, notebook and data agents |

  The capacity is in East US 2, so the settings for processing or storing Azure OpenAI data outside the capacity's
  region aren't needed.
- Tools: Azure CLI, Azure Developer CLI (`azd`), Python 3.12 and Git. No Docker needed: the image is built in Azure
  Container Registry. A .NET 10 runtime is only needed to run the server locally.
- A Claude account (the Free plan allows one custom connector).

### Deploy in 3 steps

1. **Clone the repository:**

   ```bash
   git clone https://github.com/mardianto-msft/foundry-fabric-mcp-demo.git
   cd foundry-fabric-mcp-demo
   ```

2. **Sign in** with the account that will administer the Fabric capacity:

   ```bash
   az login
   azd auth login
   ```

3. **Deploy everything** (~30-40 minutes the first time):

   ```bash
   azd up
   ```

   On the first run, azd asks for an environment name (it becomes the resource group `rg-<name>`), the subscription
   and the region (choose **East US 2**). Everything else is automated by hooks:

   | Hook | What it does |
   |---|---|
   | `preup` / `preprovision` | Generates the API key, sets you as Fabric capacity admin |
   | Provision | Creates the Azure resources ([Bicep](infra)) |
   | `postprovision` | Creates `.venv`, sets up Fabric (workspace, lakehouse, data ingestion, 4 data agents) and Foundry (connections, specialists, synthesizer), then **waits until the specialists can read Fabric** |
   | Deploy | Builds the image in Azure Container Registry and deploys the MCP server |
   | `postdeploy` | Prints the **Claude connector URL** and how to add it |

   Then follow the printed instructions to connect Claude: **Customize -> Connectors -> + Add -> Add custom
   connector**, paste the URL, keep **No sign-in**, click **Add**, enable the connector in a new chat and ask
   *"Which 3 bikes generated the most revenue in 2013, and do we have enough stock of them?"*. More options:
   [Connect Claude](#connect-claude). Show the connector details again at any time with `scripts/postdeploy.sh`.

### Clean up

**Pause the Fabric capacity between demos.** The F2 capacity is the main cost (~$0.36/hour, see
[Cost estimation](#cost-estimation)). Pausing stops its billing and keeps all data and items:

```bash
scripts/capacity.sh pause    # stop Fabric billing; questions report "data source unavailable" until resumed
scripts/capacity.sh status   # Active or Paused
scripts/capacity.sh resume   # ~1 minute; run it before the next demo
```

The container app (~$22/month), container registry (~$5/month) and OneLake storage still bill while the capacity is
paused.

**Remove everything** when you no longer need the demo:

```bash
azd down --purge
```

The `predown` hook ([predown.sh](scripts/predown.sh)) first asks whether to delete the Fabric workspace (lakehouse,
notebook, data agents), resumes the capacity if needed and deletes it, because Fabric items are not Azure resources and
`azd down` alone would leave the workspace orphaned. It asks separately because it runs before azd's own confirmation.
Then `azd down` deletes the resource group (Fabric capacity, Foundry, Container Apps, monitoring), and `--purge` also
purges the soft-deleted Foundry account so its name and quota are freed.

In non-interactive runs (CI), the hook deletes the workspace only with `DELETE_FABRIC_WORKSPACE=true`:

```bash
DELETE_FABRIC_WORKSPACE=true azd down --purge --force
```

To delete only the workspace: `.venv/bin/python scripts/delete_fabric_workspace.py --yes`. Optionally remove the local
azd environment (it holds the API key) with `azd env remove <name>`.

Then delete the custom connector in Claude (**Customize -> Connectors**).

## Architecture

```mermaid
flowchart LR
  C([claude.ai / Claude Desktop]) -- "HTTPS /mcp + API key" --> M["MCP server (Container Apps)<br/>user-assigned managed identity"]
  M -- "MAF declarative workflow" --> W{{Workflow runtime}}
  subgraph Foundry["Foundry project aw-claude"]
    DR["decision-router<br/>Microsoft-Decision-1.1"]
    S["product / sales / customer / inventory<br/>-specialist (gpt-6-luna + Fabric IQ)"]
    Y["orchestrator-synthesizer<br/>(gpt-6-luna)"]
  end
  subgraph Fabric["Fabric F2 capacity, workspace foundry-fabric-claude-demo"]
    D[("4 data agents")] --> LH[("lakehouse lh_adventureworks")]
  end
  W --> DR & S & Y
  S -- "fabricmcp-* connections<br/>project managed identity" --> D
```

| Hop | Identity / auth |
|---|---|
| Claude -> MCP server | Shared API key: `x-api-key` header, `Authorization: Bearer`, or `?key=` in the connector URL |
| MCP server -> Foundry agents and Decision-1.1 | Container app's user-assigned managed identity (**Foundry User** role, formerly Azure AI User, on the Foundry account) |
| Specialist -> Fabric data agent | Foundry project's system-assigned managed identity (`ProjectManagedIdentity` connection), Viewer on the Fabric workspace |

### Workflow

```mermaid
flowchart TD
  Q(["Question from Claude<br/>ask_adventureworks"]) --> R["<b>Router</b> - Microsoft-Decision-1.1<br/>one call, 5 yes/no checkpoints (~0.3 s)"]
  R --> S{"in_scope &ge; 0.5?"}
  S -- no --> C["Fixed clarification reply<br/>(what the assistant can answer)"]
  S -- yes --> M["Map checkpoints to specialists<br/>stock &rarr; inventory, customer segments &rarr; customer,<br/>product details &rarr; product, channel/territory/reps &rarr; sales"]
  M --> P{"product<br/>selected?"}
  P -- yes --> PA["product-specialist<br/>gpt-6-luna + ProductDataAgent"] --> SQ
  P -- no --> SQ{"sales<br/>selected?"}
  SQ -- yes --> SA["sales-specialist<br/>gpt-6-luna + SalesDataAgent"] --> CQ
  SQ -- no --> CQ{"customer<br/>selected?"}
  CQ -- yes --> CA["customer-specialist<br/>gpt-6-luna + CustomerDataAgent"] --> IQ
  CQ -- no --> IQ{"inventory<br/>selected?"}
  IQ -- yes --> IA["inventory-specialist<br/>gpt-6-luna + InventoryDataAgent"] --> Y
  IQ -- no --> Y["<b>orchestrator-synthesizer</b> (gpt-6-luna)<br/>question + all findings &rarr; one executive answer"]
  Y --> A(["Answer returned by get_answer<br/>shown verbatim in Claude"])
  C --> A
```

Specialists run in this fixed order and only when selected; each one appends its result to the findings and receives the findings gathered so
far, so e.g. the inventory specialist checks stock of the exact bikes the product specialist found.
Each step is also reported as a progress line in `get_answer`'s `steps`.

[adventureworks-orchestrator.workflow.yaml](foundry/workflows/adventureworks-orchestrator.workflow.yaml):

1. **Route** ([decision_router.py](src/decision_router.py)). Decision-1.1 scores five checkpoints; fixed rules turn them
   into specialists:

   | Checkpoint (yes/no) | Specialist |
   |---|---|
   | `in_scope`: about Adventure Works business data | below threshold -> fixed clarification reply, no specialist runs |
   | `asks_stock`: stock, inventory value, days of supply, stock-out risk | inventory |
   | `asks_customer_segments`: demographics, segments, what a customer group buys | customer |
   | `asks_product_details`: price, cost, margin, best/worst products, promotions | product (unless customer is selected) |
   | `asks_sales_org`: channel, territory, period trend, sales reps, quota | sales (unless customer is selected) |

   Threshold `DECISION_THRESHOLD=0.5`. On the 25 labelled questions in
   [tests/data/router_cases.json](tests/data/router_cases.json) it routes 25/25 correctly (stable for 0.3-0.7); a
   gpt-6-luna LLM router given the same task scored 24/25 at ~2.7 s.
2. **Specialists** run in order product -> sales -> customer -> inventory. Each gets the user's question (plus "answer
   only the part about ..." when several are selected) and the findings so far.
3. **Synthesizer** writes the final answer.

### MCP tools

| Tool | Purpose |
|---|---|
| `ask_adventureworks(question)` | Starts a job and returns a `job_id` immediately (a run takes 1-4 minutes) |
| `get_answer(job_id)` | Waits up to 25 s, then returns `status`, `steps` (router decision, specialist calls) and, when done, `answer` |

Jobs live in memory for 30 minutes; at most 3 run at once; the app runs exactly one replica. A question asked while a
new revision is rolling out (about a minute after `azd deploy`) can come back as `unknown`; ask it again.

## Resources

All in resource group `rg-<azd env name>` (default `rg-foundry-fabric-claude-demo`, East US 2):

| Resource | Notes |
|---|---|
| Foundry account + project `aw-claude` | Deployments `gpt-6-luna` (GlobalStandard 50K TPM) and `decision-router` (Microsoft-Decision-1.1, GlobalStandard 100) |
| Fabric capacity `fcawclaude*` (F2) | Workspace, lakehouse, notebook and data agents are created by scripts |
| Container Apps environment + app `ca-aw-mcp-*` | 1 CPU / 2 GiB, one replica, secret `mcp-api-key` |
| Container registry, user-assigned identity, Log Analytics, Application Insights | |

## Deployment details

[preprovision.sh](scripts/preprovision.sh) generates `MCP_API_KEY` and sets `FABRIC_CAPACITY_ADMIN` and
`AZURE_PRINCIPAL_ID` when they are missing. After an `azd down` it clears values that point at deleted resources (such
as the last deployed image), so the same environment can be deployed again. It runs as the `preup` hook of `azd up`
and the `preprovision` hook of `azd provision`. azd checks the Bicep
parameters before preprovision hooks run, so if you start a new environment with `azd provision` instead of `azd up`,
run `sh scripts/preprovision.sh` once first.

`azd provision` creates the Azure resources, then the postprovision hook ([postprovision.sh](scripts/postprovision.sh))
creates `.venv` (if missing), installs [requirements.txt](requirements.txt) and runs, in order (all idempotent,
~15-25 min the first time):

| Script | Does |
|---|---|
| [01_setup_fabric.py](scripts/01_setup_fabric.py) | Workspace on the new capacity + lakehouse |
| [02_ingest_data.py](scripts/02_ingest_data.py) | Uploads and runs the ingestion notebook (AdventureWorksDW sample; skipped when tables exist, `--force` to rerun) |
| [03_deploy_data_agents.py](scripts/03_deploy_data_agents.py) | Creates and publishes the 4 data agents |
| [04_setup_foundry.py](scripts/04_setup_foundry.py) | Project identity -> workspace Viewer, `fabricmcp-*` connections, specialists and synthesizer |
| [wait_for_fabric_access.py](scripts/wait_for_fabric_access.py) | Asks the sales specialist a small question every minute until its Fabric call succeeds (new Fabric permissions take ~10 minutes to apply; gives up after 20) |

`azd deploy` builds the [Dockerfile](Dockerfile) in Azure Container Registry (`remoteBuild`), updates the container
app and runs [postdeploy.sh](scripts/postdeploy.sh). Re-running `azd provision` keeps the
deployed image (`SERVICE_MCP_IMAGE_NAME`) and first resumes a paused Fabric capacity (ARM can't update a paused one).

After changing [requirements.txt](requirements.txt), regenerate the hash-pinned lockfile used by the image and test
the container with telemetry enabled before deploying:

```bash
.venv/bin/pip install -r requirements-dev.txt   # the venv is the tested set of versions
.venv/bin/pip freeze | grep '==' > /tmp/constraints.txt
uv pip compile requirements.txt -c /tmp/constraints.txt --generate-hashes --python-version 3.12 \
  --python-platform x86_64-manylinux_2_28 -o requirements.lock
```

## Connect Claude

Get the values:

```bash
azd env get-value MCP_URL       # https://ca-aw-mcp-....azurecontainerapps.io/mcp
azd env get-value MCP_API_KEY
```

**claude.ai / Claude Desktop / Cowork** (custom connectors sync across them): Customize -> Connectors -> **+** ->
**Add custom connector**:

- Name: `Adventure Works`
- URL: `https://<fqdn>/mcp?key=<MCP_API_KEY>` (works with **No authentication**, including the free plan)
- If your organization offers **Request headers** (beta, Owners only), you can instead use the plain URL and the
  header `x-api-key: <MCP_API_KEY>`.

Enable the connector in a chat (**+** -> Connectors) and ask, for example:

- Which 3 bikes generated the most revenue in 2013, and do we have enough stock of them?
- Which customer segments buy touring bikes, and do we have enough touring bike stock?
- Which sales reps exceeded their quota in 2013?
- What's the weather in Seattle? (clarification, no data access)

Claude calls `ask_adventureworks`, then `get_answer` until the job is done, and shows the answer.

## Test

```bash
.venv/bin/pip install -r requirements-dev.txt     # once: test tools on top of the .venv created by azd up
.venv/bin/python -m pytest                        # unit tests (router mapping, job store, API key, MCP round trip)
.venv/bin/python scripts/eval_router.py           # live Decision-1.1 routing on the labelled questions
.venv/bin/python scripts/test_data_agent.py sales "Revenue by channel in 2013?"     # Fabric data agent directly
.venv/bin/python scripts/invoke_agent.py sales-specialist "Revenue by channel in 2013?" --raw   # one Foundry agent
.venv/bin/python scripts/smoke_test.py            # deployed server: 401 checks, ?key= form, full question

# Local server (Azure CLI credential), then smoke-test it
USE_AZURE_CLI_CREDENTIAL=true .venv/bin/python src/server.py
.venv/bin/python scripts/smoke_test.py http://localhost:8000/mcp "Which sales reps exceeded their quota in 2013?"
```

## Configuration

Container environment (set by [resources.bicep](infra/resources.bicep)); local runs fall back to the azd environment:

| Variable | Default / source |
|---|---|
| `FOUNDRY_PROJECT_ENDPOINT`, `FOUNDRY_ACCOUNT_ENDPOINT` | Bicep outputs |
| `DECISION_DEPLOYMENT` / `DECISION_THRESHOLD` | `decision-router` / `0.5` |
| `MCP_API_KEY` | Container Apps secret from the azd env (never committed) |
| `AZURE_CLIENT_ID` | User-assigned identity; `USE_AZURE_CLI_CREDENTIAL=true` uses the Azure CLI login instead |
| `MAX_RUNNING_JOBS` / `LONG_POLL_SECONDS` | `3` / `25` |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | Set by Bicep; enables trace export (see [Observability](#observability-and-latency)) |

## Observability and latency

Everything is traced into the Application Insights resource `appi-awclaude-*`. It's connected to the Foundry project,
so Foundry also records server-side traces:

| Source | Spans |
|---|---|
| MCP server (`aw-mcp-server`, OpenTelemetry via [telemetry.py](src/telemetry.py)) | `tools/call ...`, `orchestration` (one per question), `step router/product/sales/customer/inventory/synthesizer`, MAF `invoke_workflow` / `executor.process ...`, `invoke_agent ...`, HTTP calls incl. the Decision API |
| Foundry Agent Service (`responsesapi`, server-side, automatic) | `invoke_agent <agent>:<version>`, `execute_tool mcp_fabric-<x>-agent...` (Fabric data agent call), `chat gpt-6-luna` |

The server sends the W3C `traceparent` header to Foundry, so **one question = one end-to-end trace** (the same
operation ID across both sources). The `step router` span also has the router decision as attributes
(`aw.router.specialists`, `aw.router.p.<checkpoint>`).

Ways to see latency per step:

- **In the tool result:** `get_answer` returns `timings`, e.g.
  `router 0.4s, product 36.2s, inventory 22.6s, synthesizer 4.5s, total 65.2s`. `scripts/smoke_test.py` prints them,
  and you can ask Claude "how long did each step take?".
- **In the portal:** Application Insights -> **Transaction search** -> pick an `orchestration` dependency -> end-to-end
  transaction view (Gantt chart). Foundry portal -> **Agents** -> **Traces** shows the server-side agent traces.
- **With KQL** (Application Insights -> Logs, or the Log Analytics workspace):

```kusto
// p50 / p95 per step (step = whole agent call; fabric = the data agent's tool call inside it)
AppDependencies
| where TimeGenerated > ago(1d)
| where Name == 'orchestration' or Name startswith 'step ' or Name startswith 'execute_tool'
    or Name == 'POST /providers/microsoft/v1/systemone'
| extend Step = case(Name startswith 'execute_tool', strcat('fabric ', extract(@'DataAgent_(\w+)DataAgent', 1, Name)),
                     Name contains 'systemone', 'decision api', Name)
| summarize runs=count(), p50_s=round(percentile(DurationMs, 50)/1000, 1), p95_s=round(percentile(DurationMs, 95)/1000, 1) by Step
| order by p50_s desc
```

```kusto
// One row per question with the duration of each step
let runs = AppDependencies | where TimeGenerated > ago(1d) and Name == 'orchestration'
    | project OperationId, Started=TimeGenerated, total_s=round(DurationMs/1000, 1);
AppDependencies
| where TimeGenerated > ago(1d) and Name startswith 'step '
| summarize steps=make_bag(bag_pack(substring(Name, 5), round(DurationMs/1000, 1))) by OperationId
| join kind=inner runs on OperationId
| project Started, total_s, steps, OperationId
| order by Started desc
```

Typical numbers: Decision-1.1 0.3-0.9 s (a few seconds on the first call after start), each specialist 20-60 s (almost
all of it the Fabric data agent's `execute_tool`), synthesizer 2-5 s. Telemetry takes 2-5 minutes to appear.
Local runs export too when `APPLICATIONINSIGHTS_CONNECTION_STRING` is set (`OTEL_SERVICE_NAME` sets the role name).

### Example measurements

Two runs from 2026-12-03, taken from the end-to-end traces in Application Insights. "Step" is the agent call as seen
by the MCP server; the indented rows are the Foundry server-side spans inside it.

**Run 1: "Which 3 bikes generated the most revenue in 2013, and do we have enough stock of them?"** (server run
locally; router picked product + inventory)

| Step | Duration | Share |
|---|---:|---:|
| **Total (`orchestration`)** | **65.2 s** | 100% |
| Router (Microsoft-Decision-1.1) | 0.9 s | 1% |
| &nbsp;&nbsp;Decision API call | 0.4 s | |
| Product specialist | 36.2 s | 56% |
| &nbsp;&nbsp;Foundry agent run | 32.2 s | |
| &nbsp;&nbsp;&nbsp;&nbsp;Fabric ProductDataAgent (`execute_tool`) | 29.5 s | |
| &nbsp;&nbsp;&nbsp;&nbsp;gpt-6-luna answer | 0.9 s | |
| Inventory specialist | 22.6 s | 35% |
| &nbsp;&nbsp;Foundry agent run | 19.7 s | |
| &nbsp;&nbsp;&nbsp;&nbsp;Fabric InventoryDataAgent (`execute_tool`) | 15.8 s | |
| &nbsp;&nbsp;&nbsp;&nbsp;gpt-6-luna answer | 2.0 s | |
| Synthesizer (gpt-6-luna) | 4.5 s | 7% |
| &nbsp;&nbsp;Foundry agent run | 3.3 s | |
| Workflow overhead (Power Fx, state, conversations) | 1.0 s | 2% |

**Run 2: "Which sales reps exceeded their quota in 2013?"** (Azure Container Apps, first question after a deploy;
router picked sales)

| Step | Duration | Share |
|---|---:|---:|
| **Total (`orchestration`)** | **30.7 s** | 100% |
| Router (Microsoft-Decision-1.1) | 3.5 s | 11% |
| &nbsp;&nbsp;Decision API call | 0.7 s | |
| &nbsp;&nbsp;First managed-identity token (cold start) | ~2.8 s | |
| Sales specialist | 23.8 s | 78% |
| &nbsp;&nbsp;Foundry agent run | 22.7 s | |
| &nbsp;&nbsp;&nbsp;&nbsp;Fabric SalesDataAgent (`execute_tool`) | 21.2 s | |
| &nbsp;&nbsp;&nbsp;&nbsp;gpt-6-luna answer | 0.6 s | |
| Synthesizer (gpt-6-luna) | 2.1 s | 7% |
| &nbsp;&nbsp;Foundry agent run | 1.6 s | |
| Workflow overhead | 1.3 s | 4% |

Takeaways:
- The **Fabric data agents take ~69% of the total** in both runs (45.2 of 65.2 s; 21.2 of 30.7 s). Faster questions
  come from better data agent instructions and few-shot examples, or fewer specialists per question.
- Specialists run **one after another** because later ones use earlier findings (inventory checks the bikes product
  found). Each extra specialist adds 20-60 s.
- Routing with Decision-1.1 costs under 1 s once warm; the LLM router it replaces took ~2.7 s.
- The synthesizer and workflow overhead add only 3-6 s.

`get_answer` returns the same per-step numbers for each question, for example
`router 0.9s, product 36.2s, inventory 22.6s, synthesizer 4.5s, total 65.2s`.

## Security notes

This is a pilot with **shared access by design**: one API key, and every caller gets the same read access to all four
data agents (public AdventureWorks sample data). Security controls in place:

| Control | Details |
|---|---|
| API key never logged | The server removes `key` from the request before anything else sees it, and a log filter masks `key=` in all log records (Uvicorn access log included). Fresh deployments never log the key. |
| Key transport | Prefer the `x-api-key` or `Authorization: Bearer` header where the Claude client supports it; `?key=` exists for claude.ai connectors without request headers and is part of the connector URL, so treat that URL like a password. |
| Key rotation | `azd env set MCP_API_KEY "$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"`, then `azd provision`, then update the connector URL in Claude. |
| Optional IP allowlist | `azd env set ALLOWED_IP_RANGES "160.79.104.0/21,153.61.208.0/20,<your IP>/32"` + `azd provision` limits ingress to Anthropic's [outbound MCP ranges](https://platform.claude.com/docs/en/api/ip-addresses) plus your machine (for `smoke_test.py`). Off by default; re-test the connector after enabling. |
| Supply chain | Base images pinned by digest, .NET copied from Microsoft's runtime image (no install script), Python packages installed with `--require-hashes` from [requirements.lock](requirements.lock). |
| Secrets in Container Apps | `MCP_API_KEY` and the Application Insights connection string are Container Apps secrets (`secretRef`). |
| Prompt injection | Earlier findings and the user question are passed between agents inside `<..._findings>` / `<user_question>` tags that the agent prompts treat as data only. The server strips images, links and HTML from the final answer so injected content can't make Claude load URLs. |
| Foundry guardrail | The model deployments use the default guardrail `Microsoft.DefaultV2`: jailbreak attempts in prompts are **blocked**; indirect attacks in prompts and in tool results (Fabric data agent output) are **detected and annotated, not blocked**. See [Recommended security hardening](#recommended-security-hardening) to make it block. |
| Not addressed (by design) | Per-user sign-in (Entra ID / OAuth): the pilot requirement is no sign-in and identical access for everyone. Row limits in prompts are not a security boundary; everyone may read all data. |

Other notes:
- The Foundry project identity can read every data agent in the workspace; any agent in that project with a
  `fabricmcp-*` connection gets the same access.
- Fabric data agents generate SQL per question, so answers can vary between runs; the synthesizer reports the period and
  any part a specialist could not answer.

## Recommended security hardening

The following optional hardening steps are not part of this deployment.
They are not required for the public-data pilot, but are recommended—especially before connecting real or sensitive
business data:

1. **Strip reference-style Markdown link/image definitions in `sanitize_answer()`.**
   [src/server.py](src/server.py) currently strips inline Markdown images (`![alt](url)`), inline links (`[text](url)`),
   and HTML tags, but does not strip reference-style definitions (for example, `[ref]: https://...` paired with
   `![x][ref]`). Extending `sanitize_answer()` to remove reference link definitions closes that remaining URL-loading
   exfiltration vector.

2. **Enable ingress IP restrictions (`ALLOWED_IP_RANGES`) or a WAF.**
   Configure `ALLOWED_IP_RANGES` (see [Security notes](#security-notes)) to restrict Container Apps ingress to Anthropic's
   outbound MCP ranges and your admin IPs, or place Azure API Management / Azure Front Door with WAF in front of the
   app.

3. **Adopt per-user authentication (Microsoft Entra ID / MCP OAuth 2.0).**
   Replace the single shared static `MCP_API_KEY` with MCP OAuth 2.0 backed by Microsoft Entra ID (or Container Apps
   built-in authentication) for short-lived tokens, per-user auditability, and easier access revocation.

4. **Enforce data-access and PII limits in Fabric rather than in prompts.**
   Prompt-only rules—such as the 20-customer cap and no-contact-details guidance in
   [foundry/agents/customer-specialist.yaml](foundry/agents/customer-specialist.yaml)—are not a security boundary under
   prompt injection. Enforce row limits, column masking, and row-level security in Fabric Lakehouse SQL views or the
   semantic layer before exposing non-public data.

5. **Make the Foundry guardrail block indirect prompt injection.**
   The `gpt-6-luna` deployment uses the default guardrail `Microsoft.DefaultV2`. Its **Indirect attack** detection
   (Prompt Shields) is enabled for prompts and for tool results (the Fabric data agent output), but only
   **annotates**; it does not block. Create a custom guardrail with Indirect attack set to block for both sources
   (Foundry portal -> **Guardrails + controls** -> **Create guardrail**, or a `Microsoft.CognitiveServices/accounts/raiPolicies`
   resource in [resources.bicep](infra/resources.bicep)) and assign it to the deployment (`raiPolicyName`). A blocked call
   fails that specialist step, and the synthesizer reports that part as unavailable.

## Cost estimation

Estimate for East US 2, pay-as-you-go **list prices in USD** from the
[Azure Retail Prices API](https://prices.azure.com/api/retail/prices) (retrieved 2026-12-03; 730 hours per month).
Token counts per question come from the traces above. Your prices may differ (agreements, currency, tax, free grants).

### Monthly total by scenario

| Scenario | Fabric capacity | Monthly total |
|---|---|---:|
| **A. Always on**, 24x7, ~100 questions/day (3,000/month) | running 730 h | **~$293** |
| **B. Demo hours**, capacity resumed 8 h x 22 workdays, ~20 questions/day | running 176 h | **~$91** |
| **C. Idle**, capacity paused, no questions | paused | **~$27** |
| **D. Scenario A with an F2 1-year reservation** | reserved | **~$186** |
| **Torn down** (`azd down --purge` + workspace deleted) | - | **$0** |

### Breakdown by service (scenario A)

| Service | SKU / size | Pricing basis | Monthly cost |
|---|---|---|---:|
| Microsoft Fabric capacity | **F2** (2 capacity units), pay-as-you-go | $0.18 per CU-hour = $0.36/h x 730 h | **$262.80** |
| Azure Container Apps (MCP server) | Consumption plan, **1 vCPU / 2 GiB**, 1 replica always on | vCPU $0.000024/s active, $0.000003/s idle; memory $0.000003/GiB-s; minus monthly free grant (180,000 vCPU-s, 360,000 GiB-s) | **$22.03** |
| Azure Container Registry | **Basic** | $0.1666/day | **$5.07** |
| gpt-6-luna (Foundry model) | **GlobalStandard**, 50K TPM (pay-per-token) | $0.10 per 1M input tokens, $0.50 per 1M output; ~4.1K input + ~0.9K output tokens per question | **$2.66** |
| Microsoft-Decision-1.1 (Foundry model) | **GlobalStandard**, capacity 100 (pay-per-token) | $0.042 per 1M tokens; ~474 tokens per question | **$0.06** |
| Log Analytics + Application Insights | Pay-as-you-go (Analytics logs), 30-day retention | $2.76/GB after 5 GB/month free; ~150 KB per question + container logs, ~1.5 GB/month | **$0.00** |
| Foundry account / project, managed identities, Foundry agents | AI Services **S0** | No standing charge; agents are billed as model tokens, and Fabric tool calls run on the Fabric capacity | **$0.00** |
| OneLake storage | Lakehouse with the AdventureWorksDW sample (< 1 GB) | Billed per GB-month, also while the capacity is paused | **< $0.10** |
| **Total** | | | **~$292.62** |

Variable cost per question is about **$0.001** (gpt-6-luna ~$0.0005-0.0009 + Decision-1.1 ~$0.00002). The Fabric data
agents' own work (SQL generation and queries) uses the F2 capacity units instead of a separate bill, so the capacity
dominates the cost. 

How the other scenarios differ from A:

| Scenario | Fabric | Container Apps | Registry | Tokens | Total |
|---|---:|---:|---:|---:|---:|
| B. Demo hours (176 h, 440 questions) | $63.36 | $22.03 | $5.07 | ~$0.40 | **~$90.86** |
| C. Idle (capacity paused) | $0.00 | $22.03 | $5.07 | $0.00 | **~$27.10** |
| D. A with F2 1-year reservation ($938 per CU per year) | $156.33 | $22.03 | $5.07 | ~$2.73 | **~$186.16** |

Notes:
- **F2 is the smallest capacity that supports data agents**, and data agent calls consume its capacity units. With many
  simultaneous users Fabric may throttle; F4 doubles the capacity cost ($525.60/month pay-as-you-go).
- Container Apps without the free grant (if another app in the subscription already uses it) costs ~$27.43/month.
  Setting `minReplicas: 0` in [resources.bicep](infra/resources.bicep) would make idle time almost free, but adds a cold
  start (about 30 s for the .NET/Power Fx runtime) and drops in-memory jobs when the app scales in.
- The Claude side costs nothing extra on the Free plan (one custom connector).

## Repository layout

```
infra/                  main.bicep (subscription scope: RG) + resources.bicep
fabric/                 ingestion notebook, data agent definitions
foundry/agents/         specialist and synthesizer prompts
foundry/workflows/      MAF declarative workflow
scripts/                setup, test and teardown scripts
src/                    server.py (MCP + jobs + API key), orchestrator.py, decision_router.py, telemetry.py, config.py
tests/                  unit tests and the labelled routing questions
```

## License

This project is licensed under the [MIT License](LICENSE). Microsoft Fabric, Microsoft Foundry, Azure and Claude are
subject to their own terms of service.
