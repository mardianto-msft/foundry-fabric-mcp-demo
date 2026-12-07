"""OpenTelemetry for the MCP server: export to Application Insights and time each orchestration step.

- `setup()` sends traces to Application Insights (APPLICATIONINSIGHTS_CONNECTION_STRING) and enables the Agent
  Framework instrumentation (workflow, executor and invoke_agent spans). httpx calls (OpenAI/Foundry client) are traced
  too, so the W3C `traceparent` header is sent to Foundry.
- `TimedAgent` wraps an agent bound in the workflow: it creates a `step <name>` span and records the step duration
  in a per-run list, which the job returns as `timings`.
"""
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

from opentelemetry import trace

log = logging.getLogger("aw-mcp")
tracer = trace.get_tracer("aw-mcp")
_configured = False


def setup(service_name: str = "aw-mcp-server") -> bool:
    global _configured
    conn = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING")
    if _configured or not conn:
        return _configured
    os.environ.setdefault("OTEL_SERVICE_NAME", service_name)
    from azure.monitor.opentelemetry import configure_azure_monitor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

    from agent_framework.observability import enable_instrumentation

    configure_azure_monitor(connection_string=conn, logger_name="aw-mcp")
    HTTPXClientInstrumentor().instrument()
    enable_instrumentation()
    _configured = True
    log.info("Telemetry: exporting to Application Insights as %s", service_name)
    return True


@dataclass
class TimedAgent:
    """Delegating agent that records how long each workflow step takes."""

    inner: Any
    step: str
    timings: list[dict[str, Any]]
    id: str = field(init=False)
    name: str | None = field(init=False)
    description: str | None = field(init=False)

    def __post_init__(self):
        self.id = getattr(self.inner, "id", self.step)
        self.name = getattr(self.inner, "name", self.step)
        self.description = getattr(self.inner, "description", None)

    async def run(self, messages: Any = None, *, stream: bool = False, session: Any = None, **kwargs: Any) -> Any:
        start = time.perf_counter()
        status = "ok"
        with tracer.start_as_current_span(f"step {self.step}", attributes={"aw.step": self.step}) as span:
            try:
                return await self.inner.run(messages, stream=stream, session=session, **kwargs)
            except Exception:
                status = "error"
                raise
            finally:
                seconds = round(time.perf_counter() - start, 1)
                span.set_attribute("aw.step.seconds", seconds)
                self.timings.append({"step": self.step, "seconds": seconds, "status": status})

    def create_session(self, **kwargs: Any) -> Any:
        return self.inner.create_session(**kwargs)

    def get_session(self, *args: Any, **kwargs: Any) -> Any:
        return self.inner.get_session(*args, **kwargs)
