import pytest

from orchestrator import step_name
from telemetry import TimedAgent


class _Agent:
    id, name, description = "a", "sales-specialist", None

    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    async def run(self, messages=None, *, stream=False, session=None, **kwargs):
        self.calls.append((messages, kwargs))
        if self.fail:
            raise RuntimeError("boom")
        return "ok"


async def test_timed_agent_delegates_and_records_duration():
    timings, inner = [], _Agent()
    agent = TimedAgent(inner, "sales", timings)
    assert agent.name == "sales-specialist"
    assert await agent.run("q", options={"x": 1}) == "ok"
    assert inner.calls == [("q", {"options": {"x": 1}})]
    assert timings[0]["step"] == "sales" and timings[0]["status"] == "ok" and timings[0]["seconds"] >= 0


async def test_timed_agent_records_errors():
    timings = []
    with pytest.raises(RuntimeError):
        await TimedAgent(_Agent(fail=True), "sales", timings).run("q")
    assert timings[0]["status"] == "error"


def test_step_names():
    assert [step_name(n) for n in ("orchestrator-router", "inventory-specialist", "orchestrator-synthesizer")] == \
        ["router", "inventory", "synthesizer"]
