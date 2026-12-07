import asyncio

import httpx
import pytest

import server
from server import ApiKeyMiddleware, JobStore


async def _runner(question):
    yield "status", "[Router] step"
    await asyncio.sleep(0.05)
    yield "answer", f"Answer to {question}"
    yield "timings", [{"step": "router", "seconds": 0.3, "status": "ok"}]


async def _failing_runner(question):
    yield "status", "[Router] step"
    raise RuntimeError("boom")
    yield  # pragma: no cover


async def test_job_completes_with_steps_and_answer():
    store = JobStore(_runner)
    job = store.start("Q?")
    view = await store.wait(job.id, timeout=0.01)
    assert view["status"] in ("running", "done")
    await job.task
    view = await store.wait(job.id, timeout=0.01)
    assert view["status"] == "done" and view["answer"] == "Answer to Q?" and view["steps"] == ["[Router] step"]
    assert view["timings"] == [{"step": "router", "seconds": 0.3, "status": "ok"}]


async def test_job_error_is_reported():
    store = JobStore(_failing_runner)
    job = store.start("Q?")
    await job.task
    view = await store.wait(job.id)
    assert view["status"] == "error" and "boom" in view["error"]


async def test_concurrency_cap_and_unknown_job():
    store = JobStore(_runner, max_running=1)
    store.start("a")
    with pytest.raises(RuntimeError):
        store.start("b")
    assert (await store.wait("nope"))["status"] == "unknown"


async def test_finished_jobs_expire():
    store = JobStore(_runner, ttl=0)
    job = store.start("a")
    await job.task
    store._expire()
    assert job.id not in store.jobs


async def _ok_app(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


@pytest.mark.parametrize("headers,path,status", [
    ({}, "/mcp", 401),
    ({"x-api-key": "wrong"}, "/mcp", 401),
    ({"x-api-key": "secret"}, "/mcp", 200),
    ({"authorization": "Bearer secret"}, "/mcp", 200),
    ({"authorization": "Bearer wrong"}, "/mcp", 401),
    ({}, "/mcp?key=secret", 200),
    ({}, "/mcp?key=wrong", 401),
    ({}, "/health", 200),
])
async def test_api_key_middleware(headers, path, status):
    app = ApiKeyMiddleware(_ok_app, "secret")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
        assert (await client.get(path, headers=headers)).status_code == status


async def test_mcp_tools_end_to_end(monkeypatch):
    """Real MCP streamable-HTTP round trip through the API-key middleware with a fake workflow runner."""
    monkeypatch.setattr(server, "store", JobStore(_runner))
    monkeypatch.setenv("MCP_API_KEY", "secret")
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    app = server.create_app()
    inner = app.app
    async with inner.router.lifespan_context(inner):
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 headers={"x-api-key": "secret"})
        async with http, streamable_http_client("http://test/mcp", http_client=http) as (read, write, *_):
            async with ClientSession(read, write) as session:
                await session.initialize()
                names = {t.name for t in (await session.list_tools()).tools}
                assert names == {"ask_adventureworks", "get_answer"}
                started = (await session.call_tool("ask_adventureworks", {"question": "Q?"})).structured_content
                for _ in range(20):
                    view = (await session.call_tool("get_answer", {"job_id": started["job_id"]})).structured_content
                    if view["status"] == "done":
                        break
                assert view["answer"] == "Answer to Q?"


def test_strip_key_keeps_other_parameters():
    from server import strip_key
    assert strip_key(b"key=secret&a=1") == b"a=1"
    assert strip_key(b"key=secret") == b""


def test_redact_filter_masks_key_in_access_log_args():
    import logging

    from server import RedactKeyFilter
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s" %d',
                               ("1.2.3.4", "POST", "/mcp?key=secret", 200), None)
    RedactKeyFilter().filter(record)
    assert "secret" not in record.getMessage() and "key=<redacted>" in record.getMessage()


async def test_downstream_app_never_sees_key():
    seen = {}

    async def app(scope, receive, send):
        seen["qs"] = scope["query_string"]
        await _ok_app(scope, receive, send)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=ApiKeyMiddleware(app, "secret")),
                                 base_url="http://t") as client:
        assert (await client.get("/mcp?key=secret&x=1")).status_code == 200
    assert seen["qs"] == b"x=1"


def test_sanitize_answer_removes_images_links_and_html():
    from server import sanitize_answer
    text = "Top bike ![x](https://evil/?d=secret) see [docs](https://evil) <img src=x> stock < 30 days > ok\n| a | b |"
    out = sanitize_answer(text)
    assert "evil" not in out and "<img" not in out
    assert "see docs" in out and "stock < 30 days > ok" in out and "| a | b |" in out
