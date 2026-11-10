"""Tool registry contract, run events, per-user isolation of those events, and the catalog / runs API."""
import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine
from starlette.websockets import WebSocketDisconnect

from backend.app.agents.registry import global_agent_registry
from backend.app.api import auth as auth_api
from backend.app.api.routes import get_session
from backend.app.config import settings
from backend.app.events import run_events
from backend.app.events.run_events import hub, run_scope
from backend.app.main import app
from backend.app.tools import tool_executor as te
from backend.app.tools.registry import READY, TOOLS, UNAVAILABLE, ready_tool_names
from backend.app.tools.tool_executor import ToolExecutor

SECRET = "unit-test-secret-" + "k" * 40
PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def clean_hub():
    hub.clear()
    yield
    hub.clear()


# ── registry contract ─────────────────────────────────────────────────────────

def test_utc_timestamps_written_with_a_trailing_z_can_be_read_back_on_any_python():
    from backend.app.schemas.p18_contracts import validate_timezone_aware
    for text in ("2026-11-08T17:17:17.642007Z", "2026-11-08T17:17:17z", "2026-11-08T17:17:17+00:00"):
        assert validate_timezone_aware(text).utcoffset().total_seconds() == 0
    with pytest.raises(ValueError):
        validate_timezone_aware("2026-11-08T17:17:17")            # naive timestamps are still refused


def test_every_ready_tool_has_a_handler_and_nothing_else_does():
    handlers = set(ToolExecutor().handlers)
    assert handlers == set(ready_tool_names())


def test_unavailable_tools_explain_why():
    for spec in TOOLS.values():
        if spec.status == UNAVAILABLE:
            assert spec.reason.strip(), spec.name
        assert spec.status in (READY, UNAVAILABLE)
        assert spec.label.strip() and spec.description.strip(), spec.name


def test_every_tool_an_agent_declares_is_registered():
    unknown = {(k, t) for k, d in global_agent_registry.definitions.items() for t in (d.get("tools") or [])
               if t not in TOOLS}
    assert not unknown, unknown


def test_destructive_tools_can_only_be_ready_behind_an_approval():
    for s in TOOLS.values():
        if s.kind == "destructive" and s.status == READY:
            assert s.needs_approval and s.approval_prompt, s.name


# ── the hub ───────────────────────────────────────────────────────────────────

def test_emit_outside_a_run_does_nothing():
    assert run_events.emit("tool.started", tool="x") is None
    assert hub.recent_runs("u1") == []


def test_run_scope_brackets_a_run_and_orders_events():
    with run_scope("u1", "s1", agent="maya", summary="hello") as run:
        run_events.emit("stage.entered", stage="classify", label="x")
        run.agent = "byte"
    events = hub.events_for(run.run_id, "u1")
    assert [e["type"] for e in events] == ["run.started", "stage.entered", "run.finished"]
    assert [e["seq"] for e in events] == [1, 2, 3]
    assert events[-1]["agent"] == "byte" and events[-1]["outcome"] == "ok"
    assert events[0]["summary"] == "hello"


def test_a_failing_run_still_finishes_with_an_error_outcome():
    with pytest.raises(ValueError):
        with run_scope("u1") as run:
            raise ValueError("boom")
    assert hub.events_for(run.run_id, "u1")[-1]["outcome"] == "error"


def test_events_of_one_user_are_invisible_to_another():
    with run_scope("alice") as run:
        pass
    assert hub.events_for(run.run_id, "alice") is not None
    assert hub.events_for(run.run_id, "bob") is None
    assert hub.recent_runs("bob") == []
    assert [r["run_id"] for r in hub.recent_runs("alice")] == [run.run_id]


def test_a_client_cannot_hijack_or_forge_a_run_id():
    with run_scope("alice", run_id="shared-run-id-1") as a:
        pass
    with run_scope("bob", run_id="shared-run-id-1") as b:   # already owned by alice
        pass
    assert b.run_id != "shared-run-id-1"
    assert all(e["run_id"] == "shared-run-id-1" for e in hub.events_for("shared-run-id-1", "alice"))
    with run_scope("bob", run_id="../../etc") as c:
        pass
    assert c.run_id.startswith("run_")
    with run_scope("alice", run_id="my-own-run-0001") as d:
        pass
    assert d.run_id == "my-own-run-0001"


def test_replay_after_a_sequence_number():
    with run_scope("u") as run:
        run_events.emit("stage.entered", stage="a", label="a")
    later = hub.events_for(run.run_id, "u", after_seq=2)
    assert [e["type"] for e in later] == ["run.finished"]


def test_event_store_is_bounded():
    for i in range(run_events.MAX_RUNS + 20):
        with run_scope("u"):
            pass
    assert len(hub._events) == run_events.MAX_RUNS


@pytest.mark.asyncio
async def test_subscribers_only_receive_their_own_users_events():
    mine, theirs = hub.subscribe("alice"), hub.subscribe("bob")
    with run_scope("alice", summary="s"):
        pass
    await asyncio.sleep(0)
    got = []
    while not mine.empty():
        got.append(mine.get_nowait()["type"])
    assert got == ["run.started", "run.finished"]
    assert theirs.empty()


# ── executor events ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_tool_calls_emit_started_then_finished_with_real_status(monkeypatch):
    from backend.app.tools import registry
    monkeypatch.setitem(registry.TOOLS, "ghost_scanner", registry._off("ghost_scanner", "Ghost scanner", "x", "Security", "Not built yet."))
    ex = ToolExecutor()
    with run_scope("u1") as run:
        out = await ex.execute_agent_tools("shield", ["cipher_encryption_tool", "ghost_scanner", "no_such_tool"], "abc")
    tools = [e for e in hub.events_for(run.run_id, "u1") if e["type"].startswith("tool.")]
    assert [(e["type"], e["tool"]) for e in tools] == [
        ("tool.started", "cipher_encryption_tool"), ("tool.finished", "cipher_encryption_tool"),
        ("tool.started", "ghost_scanner"), ("tool.finished", "ghost_scanner"),
        ("tool.started", "no_such_tool"), ("tool.finished", "no_such_tool"),
    ]
    finished = {e["tool"]: e for e in tools if e["type"] == "tool.finished"}
    assert finished["cipher_encryption_tool"]["status"] == "ok"
    assert finished["ghost_scanner"]["status"] == "unavailable"
    assert finished["ghost_scanner"]["summary"]            # says why, from the registry
    assert finished["no_such_tool"]["status"] == "unavailable"
    assert all(isinstance(e["duration_ms"], int) for e in finished.values())
    assert tools[0]["call_id"] == tools[1]["call_id"] != tools[2]["call_id"]
    assert out["ghost_scanner"]["status"] == "unavailable"


@pytest.mark.asyncio
async def test_a_tool_that_raises_is_reported_as_an_error():
    ex = ToolExecutor()

    async def boom(agent, tool, query):
        raise RuntimeError("search backend down")

    ex.handlers["web_search"] = boom
    with run_scope("u1") as run:
        out = await ex.execute_agent_tools("echo", ["web_search"], "news")
    assert out["web_search"]["status"] == "error"
    done = [e for e in hub.events_for(run.run_id, "u1") if e["type"] == "tool.finished"][0]
    assert done["status"] == "error" and "search backend down" in done["summary"]


@pytest.mark.asyncio
async def test_a_tool_can_report_progress_and_the_summary_comes_from_its_result():
    ex = ToolExecutor()

    async def slow(agent, tool, query):
        te.report_progress("Reading source 1", step=1, total=2)
        te.report_progress("Reading source 2", step=2, total=2)
        return {"status": "success", "search_results": [1, 2, 3]}

    ex.handlers["web_search"] = slow
    with run_scope("u1") as run:
        await ex.execute_agent_tools("echo", ["web_search"], "x")
    events = hub.events_for(run.run_id, "u1")
    progress = [e for e in events if e["type"] == "tool.progress"]
    assert [(p["step"], p["total"], p["message"]) for p in progress] == [(1, 2, "Reading source 1"), (2, 2, "Reading source 2")]
    assert progress[0]["call_id"] == [e for e in events if e["type"] == "tool.started"][0]["call_id"]
    assert [e for e in events if e["type"] == "tool.finished"][0]["summary"] == "3 results"


@pytest.mark.asyncio
async def test_degraded_and_blocked_results_keep_their_meaning():
    ex = ToolExecutor()

    async def degraded(agent, tool, query):
        return {"status": "degraded", "note": "No embeddings."}

    async def blocked(agent, tool, query):
        return {"status": "violation", "error": "outside jail"}

    ex.handlers["memory_retriever"], ex.handlers["security_jail_checker"] = degraded, blocked
    with run_scope("u1") as run:
        await ex.execute_agent_tools("byte", ["memory_retriever", "security_jail_checker"], "x")
    status = {e["tool"]: e["status"] for e in hub.events_for(run.run_id, "u1") if e["type"] == "tool.finished"}
    assert status == {"memory_retriever": "degraded", "security_jail_checker": "blocked"}


@pytest.mark.asyncio
async def test_tools_still_run_and_emit_nothing_outside_a_run():
    out = await ToolExecutor().execute_agent_tools("shield", ["cipher_encryption_tool"], "abc")
    assert out["cipher_encryption_tool"]["status"] == "success"
    assert hub.recent_runs("local") == []


# ── API ───────────────────────────────────────────────────────────────────────

@pytest.fixture
def client(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    def override():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    monkeypatch.setattr(settings, "SECRET_KEY", SECRET)
    monkeypatch.setattr(settings, "AUTH_MODE", "off")
    auth_api.login_limiter.clear()
    auth_api.register_limiter.clear()
    yield TestClient(app)
    app.dependency_overrides.pop(get_session, None)
    auth_api.login_limiter.clear()
    auth_api.register_limiter.clear()


def _token(client, email):
    return client.post("/api/auth/register", json={"email": email, "password": PASSWORD}).json()["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_catalog_lists_every_agent_department_and_tool_from_the_registry(client):
    body = client.get("/api/catalog").json()
    assert len(body["agents"]) == len(global_agent_registry.definitions)
    assert {t["name"] for t in body["tools"]} == set(TOOLS)
    shield = next(a for a in body["agents"] if a["key"] == "shield")
    by_name = {t["name"]: t for t in shield["tools"]}
    assert by_name["cyber_vulnerability_scanner"]["status"] == "ready"
    assert by_name["security_jail_checker"]["status"] == "ready"
    assert shield["tool_count"] == 2 and shield["ready_tool_count"] == 2 and shield["fully_equipped"] is True
    depts = {d["name"]: d for d in body["departments"]}
    assert set(depts) == {a["department"] for a in body["agents"]}
    assert all(d["verified"] == d["verification"]["verified"] and d["verification"]["state"] in ("never_run", "stale", "failed", "verified") for d in depts.values())
    assert sum(d["agent_count"] for d in depts.values()) == len(body["agents"])
    assert all(d["color"].startswith("#") for d in depts.values())


def test_run_history_and_replay_are_private_to_each_user(client, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_MODE", "required")
    alice, bob = _token(client, "alice@example.com"), _token(client, "bob@example.com")
    alice_id = client.get("/api/auth/me", headers=_auth(alice)).json()["id"]
    with run_scope(alice_id, summary="alice's secret question") as run:
        run_events.emit("tool.started", call_id="c1", tool="web_search", label="Web search", agent="echo",
                        kind="read", input_summary="alice's secret question")
    assert client.get(f"/api/runs/{run.run_id}/events", headers=_auth(alice)).status_code == 200
    assert client.get(f"/api/runs/{run.run_id}/events", headers=_auth(bob)).status_code == 404
    assert client.get(f"/api/runs/{run.run_id}/events").status_code == 401
    assert [r["run_id"] for r in client.get("/api/runs", headers=_auth(alice)).json()["runs"]] == [run.run_id]
    assert client.get("/api/runs", headers=_auth(bob)).json()["runs"] == []


def test_runs_socket_requires_a_token_and_streams_only_own_events(client, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_MODE", "required")
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/runs"):
            pass
    alice, bob = _token(client, "alice@example.com"), _token(client, "bob@example.com")
    alice_id = client.get("/api/auth/me", headers=_auth(alice)).json()["id"]
    bob_id = client.get("/api/auth/me", headers=_auth(bob)).json()["id"]
    with client.websocket_connect(f"/ws/runs?token={alice}") as ws:
        with run_scope(bob_id, summary="bob only"):
            pass
        with run_scope(alice_id, summary="alice only"):
            pass
        first = ws.receive_json()
        assert first["type"] == "run.started" and first["summary"] == "alice only"   # bob's events never arrived
        assert ws.receive_json()["type"] == "run.finished"


def test_a_conversation_opens_a_run_and_returns_its_id(client, monkeypatch):
    class FakeWorkflow:
        async def ainvoke(self, state):
            run_events.emit("stage.entered", stage="classify", label="Understanding the request")
            await ToolExecutor().execute_agent_tools("byte", ["cipher_encryption_tool"], state["user_input"])
            run_events.emit("agent.handoff", **{"from": "maya", "to": "byte", "reason": "specialist_execution"})
            return {"current_agent": "byte", "target_agent": "byte", "agent_response": "done",
                    "tool_outputs": {}, "emotion": "calm"}

    import backend.app.agents.graph as graph
    monkeypatch.setattr(graph, "langgraph_agentic_workflow", FakeWorkflow())
    res = client.post("/api/conversations", json={"message": "hash this please", "session_id": "sess_test_run_events",
                                                 "run_id": "client-chosen-run-1"})
    assert res.status_code == 200, res.text
    assert res.json()["run_id"] == "client-chosen-run-1"
    events = client.get("/api/runs/client-chosen-run-1/events").json()["events"]
    assert [e["type"] for e in events] == [
        "run.started", "stage.entered", "tool.started", "tool.finished", "agent.handoff", "run.finished"]
    assert events[-1]["agent"] == "byte" and events[-1]["outcome"] == "ok"
    assert events[0]["summary"] == "hash this please"


def test_tools_that_did_not_run_are_not_reported_as_having_run(client, monkeypatch):
    class FakeWorkflow:
        async def ainvoke(self, state):
            out = await ToolExecutor().execute_agent_tools("shield", ["cipher_encryption_tool", "context_reset"], "x")
            return {"current_agent": "shield", "target_agent": "shield", "agent_response": "ok", "tool_outputs": out}

    import backend.app.agents.graph as graph
    monkeypatch.setattr(graph, "langgraph_agentic_workflow", FakeWorkflow())
    body = client.post("/api/conversations", json={"message": "scan", "session_id": "sess_unavail"}).json()
    assert body["tools_ran"] == ["cipher_encryption_tool"]
    assert body["tools_unavailable"] == ["context_reset"]
    assert body["tools_executed"] == body["tools_ran"]
