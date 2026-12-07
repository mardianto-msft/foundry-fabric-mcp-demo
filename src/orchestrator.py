"""Build and run the Adventure Works declarative workflow (Microsoft Agent Framework).

`orchestrator-router` is bound to DecisionRouter (Microsoft-Decision-1.1); every other agent name in the workflow YAML
is bound to the Foundry prompt agent of the same name (gpt-6-luna).
"""
import os
import pathlib
import re
import time
from collections.abc import AsyncIterator
from typing import Any

os.environ.setdefault("DOTNET_ROOT", str(pathlib.Path.home() / ".dotnet"))

from agent_framework.declarative import WorkflowFactory  # noqa: E402
from agent_framework.foundry import FoundryAgent  # noqa: E402

from config import ROOT, setting  # noqa: E402
from decision_router import DecisionRouter  # noqa: E402
from telemetry import TimedAgent, tracer  # noqa: E402

WORKFLOW = ROOT / "foundry" / "workflows" / "adventureworks-orchestrator.workflow.yaml"
ROUTER = "orchestrator-router"


def agent_names() -> list[str]:
    return sorted(set(re.findall(r"^\s*name:\s*([\w-]+)\s*$", WORKFLOW.read_text(), flags=re.M)))


def step_name(agent_name: str) -> str:
    """orchestrator-router -> router, sales-specialist -> sales, orchestrator-synthesizer -> synthesizer."""
    return agent_name.removeprefix("orchestrator-").removesuffix("-specialist")


def build_workflow(credential, timings: list | None = None):
    """Bind every agent name in the YAML; each binding is wrapped in TimedAgent to record its step duration."""
    timings = [] if timings is None else timings
    router = DecisionRouter(endpoint=setting("FOUNDRY_ACCOUNT_ENDPOINT"),
                            deployment=setting("DECISION_DEPLOYMENT", "decision-router"),
                            credential=credential, threshold=float(setting("DECISION_THRESHOLD", "0.5")))
    agents = {name: FoundryAgent(project_endpoint=setting("FOUNDRY_PROJECT_ENDPOINT"), agent_name=name,
                                 credential=credential, timeout=900)
              for name in agent_names() if name != ROUTER}
    agents[ROUTER] = router
    timed = {name: TimedAgent(agent, step_name(name), timings) for name, agent in agents.items()}
    return WorkflowFactory(agents=timed).create_workflow_from_yaml_path(WORKFLOW), router


def router_status(decision: dict) -> str:
    p = decision["probabilities"]
    picked = ", ".join(decision["specialists"]) or "none (out of scope)"
    checks = ", ".join(f"{k} {v:.2f}" for k, v in p.items())
    return f"[Router] Microsoft-Decision-1.1 ({decision['latency_ms']} ms) -> {picked} | {checks}"


async def stream_answer(question: str, credential) -> AsyncIterator[tuple[str, Any]]:
    """Run the workflow; yield ("status", text) per step, ("answer", text) chunks of the final answer and finally
    ("timings", [{"step", "seconds", "status"}, ...]) with the duration of every agent call."""
    timings: list[dict[str, Any]] = []
    workflow, router = build_workflow(credential, timings)
    start = time.perf_counter()
    with tracer.start_as_current_span("orchestration", attributes={"aw.question.length": len(question)}) as span:
        routed = False
        async for event in workflow.run(question, stream=True):
            if event.type != "output":
                continue
            if not routed and router.last_decision:
                routed = True
                span.set_attribute("aw.specialists", ",".join(router.last_decision["specialists"]) or "none")
                yield "status", router_status(router.last_decision)
            text = event.data if isinstance(event.data, str) else getattr(event.data, "text", str(event.data))
            yield ("status" if (event.executor_id or "").startswith("status_") else "answer"), text
        total = round(time.perf_counter() - start, 1)
        span.set_attribute("aw.total.seconds", total)
    yield "timings", timings + [{"step": "total", "seconds": total, "status": "ok"}]
