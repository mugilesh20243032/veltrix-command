"""Phase D: one user's data, sessions, files and activity are invisible to every other user, and the platform-owner routes
are closed to ordinary accounts. Every test registers real accounts through the API and uses the real routes."""
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from backend.app.api import auth as auth_api
from backend.app.api.routes import get_session
from backend.app.config import settings
from backend.app.main import app
from backend.app.memory.manager import global_memory_manager
from backend.app.models.entities import AgentMemory, Meeting, Report, Task
from backend.app.sessions import global_session_manager

SECRET = "unit-test-secret-" + "k" * 40
PASSWORD = "correct horse battery"


@pytest.fixture
def api(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    def override():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    monkeypatch.setattr(settings, "SECRET_KEY", SECRET)
    monkeypatch.setattr(settings, "AUTH_MODE", "required")
    monkeypatch.setattr(settings, "OWNER_EMAILS", "boss@example.com")
    auth_api.login_limiter.clear()
    auth_api.register_limiter.clear()
    client = TestClient(app)
    client.engine = engine
    yield client
    app.dependency_overrides.pop(get_session, None)
    auth_api.login_limiter.clear()
    auth_api.register_limiter.clear()


def signup(api, email):
    res = api.post("/api/auth/register", json={"email": email, "password": PASSWORD})
    assert res.status_code == 201, res.text
    body = res.json()
    return {"id": body["user"]["id"], "plan": body["user"]["plan"], "headers": {"Authorization": f"Bearer {body['access_token']}"}}


@pytest.fixture
def alice(api):
    return signup(api, "alice@example.com")


@pytest.fixture
def bob(api):
    return signup(api, "bob@example.com")


@pytest.fixture
def boss(api):
    return signup(api, "boss@example.com")


# ── tasks ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_user_only_sees_and_changes_their_own_tasks(api, alice, bob):
    made = api.post("/api/tasks", json={"title": "Alice's launch plan", "description": "private"}, headers=alice["headers"])
    assert made.status_code == 200
    task_id = made.json()["task_id"]

    assert [t["task_id"] for t in api.get("/api/tasks", headers=alice["headers"]).json()] == [task_id]
    assert api.get("/api/tasks", headers=bob["headers"]).json() == []
    assert api.get(f"/api/tasks/{task_id}", headers=bob["headers"]).status_code == 404
    assert api.delete(f"/api/tasks/{task_id}", headers=bob["headers"]).status_code == 404
    api.delete("/api/tasks", headers=bob["headers"])                                   # Bob clearing his queue...
    assert api.get(f"/api/tasks/{task_id}", headers=alice["headers"]).status_code == 200   # ...never touches Alice's
    assert api.delete(f"/api/tasks/{task_id}", headers=alice["headers"]).status_code == 200


def test_task_ids_stay_unique_after_a_delete(api, alice, bob):
    ids = [api.post("/api/tasks", json={"title": f"t{i}"}, headers=h).json()["task_id"] for i, h in enumerate([alice["headers"], bob["headers"], alice["headers"]])]
    assert len(set(ids)) == 3
    api.delete(f"/api/tasks/{ids[0]}", headers=alice["headers"])
    new_id = api.post("/api/tasks", json={"title": "after delete"}, headers=bob["headers"]).json()["task_id"]
    assert new_id not in ids


# ── conversation sessions ────────────────────────────────────────────────────────────────────────────────────

def test_a_session_belongs_to_the_user_who_started_it(api, alice, bob):
    sid = "sess_isolation_one"
    assert api.post("/api/conversations/agent", json={"session_id": sid, "connected_agent": "byte"}, headers=alice["headers"]).status_code == 200

    # Bob, knowing the id, gets exactly what he would get for a session that does not exist.
    assert api.post("/api/conversations/agent", json={"session_id": sid, "connected_agent": "shield"}, headers=bob["headers"]).status_code == 404
    assert api.get("/api/conversations/handoff/pending", params={"session_id": sid}, headers=bob["headers"]).status_code == 404
    assert api.post("/api/conversations/reset", json={"session_id": sid}, headers=bob["headers"]).status_code == 404
    assert api.post("/api/conversations/handoff/accept", json={"session_id": sid}, headers=bob["headers"]).status_code == 404
    assert api.post("/api/conversations", json={"message": "what did we discuss?", "session_id": sid}, headers=bob["headers"]).status_code == 404

    # None of that disturbed Alice's session.
    assert global_session_manager.connected_agents_view.get(sid) == "byte"
    assert api.get("/api/conversations/handoff/pending", params={"session_id": sid}, headers=alice["headers"]).status_code == 200
    assert api.post("/api/conversations/reset", json={"session_id": sid}, headers=alice["headers"]).status_code == 200


def test_a_reset_session_can_be_started_again_by_anyone(api, alice, bob):
    sid = "sess_isolation_two"
    api.post("/api/conversations/agent", json={"session_id": sid, "connected_agent": "byte"}, headers=alice["headers"])
    api.post("/api/conversations/reset", json={"session_id": sid}, headers=alice["headers"])
    assert api.post("/api/conversations/agent", json={"session_id": sid, "connected_agent": "forge"}, headers=bob["headers"]).status_code == 200
    global_session_manager.reset_session(sid)


# ── meetings, reports, memory ────────────────────────────────────────────────────────────────────────────────

def test_meetings_and_reports_are_per_user(api, alice, bob):
    with Session(api.engine) as s:
        s.add(Meeting(title="Alice council", user_id=alice["id"]))
        s.add(Meeting(title="Bob council", user_id=bob["id"]))
        s.add(Report(title="Alice briefing", content="a", user_id=alice["id"]))
        s.commit()
    assert [m["title"] for m in api.get("/api/council/meetings", headers=alice["headers"]).json()] == ["Alice council"]
    assert [m["title"] for m in api.get("/api/council/meetings", headers=bob["headers"]).json()] == ["Bob council"]
    assert [r["title"] for r in api.get("/api/reports/daily", headers=alice["headers"]).json()] == ["Alice briefing"]
    assert api.get("/api/reports/daily", headers=bob["headers"]).json() == []


def test_memories_are_per_user_even_when_the_vector_index_returns_everyones(api, alice, bob, monkeypatch):
    with Session(api.engine) as s:
        mine = AgentMemory(agent_key="byte", session_id="s", content="Alice prefers CUDA", user_id=alice["id"])
        theirs = AgentMemory(agent_key="byte", session_id="s", content="Bob's secret plan", user_id=bob["id"])
        s.add(mine)
        s.add(theirs)
        s.commit()
        ids = [theirs.id, mine.id]

    # No query: newest first, scoped.
    assert [m["content"] for m in api.get("/api/memory/byte", headers=alice["headers"]).json()] == ["Alice prefers CUDA"]
    assert [m["content"] for m in api.get("/api/memory/byte", headers=bob["headers"]).json()] == ["Bob's secret plan"]

    # With a query, the vector index knows only the agent and returns both memories; the database decides who owns them.
    monkeypatch.setattr(global_memory_manager, "_semantic_ids", lambda agent, query, limit: ids)
    found = api.get("/api/memory/byte", params={"query": "plans"}, headers=alice["headers"]).json()
    assert [m["content"] for m in found] == ["Alice prefers CUDA"]
    assert global_memory_manager.last_search_mode == "semantic"
    assert "Bob's secret plan" not in str(api.get("/api/memory/byte", params={"query": "secret"}, headers=alice["headers"]).json())


# ── files ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_each_user_gets_a_folder_of_their_own(tmp_path):
    from backend.app.tools.impl._common import user_folder
    base = str(tmp_path)
    assert user_folder(base, "local") == base                              # single-user installs keep working as before
    a, b = user_folder(base, "u-1"), user_folder(base, "u-2")
    assert a != b and os.path.isdir(a) and os.path.dirname(a) == os.path.join(base, "users")
    # Hostile or odd ids cannot escape or collide.
    for hostile in ("../../etc", "a/b", "a b", "..", "C:\\x"):
        folder = user_folder(base, hostile)
        assert os.path.commonpath([base, os.path.realpath(folder)]) == os.path.realpath(base)
        assert os.path.dirname(folder) == os.path.join(base, "users")
    assert user_folder(base, "a/b") != user_folder(base, "a_b")


def test_document_parsing_is_limited_to_the_callers_own_folder(api, alice, bob):
    from backend.app.tools.impl._common import workspace_dir
    alice_folder = workspace_dir(alice["id"])
    with open(os.path.join(alice_folder, "plan.txt"), "w", encoding="utf-8") as fh:
        fh.write("Alice's confidential plan")

    own = api.post("/api/documents/parse", json={"file_path": "plan.txt"}, headers=alice["headers"])
    assert own.status_code == 200 and "confidential plan" in str(own.json())

    # Bob cannot reach it by relative name, by Alice's absolute path, or by climbing out of his own folder.
    assert api.post("/api/documents/parse", json={"file_path": "plan.txt"}, headers=bob["headers"]).status_code == 404
    for path in (os.path.join(alice_folder, "plan.txt"), "../" + os.path.basename(alice_folder) + "/plan.txt", "../../plan.txt"):
        res = api.post("/api/documents/parse", json={"file_path": path}, headers=bob["headers"])
        assert res.status_code == 403 and "confidential" not in res.text, path

    # The server's own files are off limits to everyone.
    for path in ("/etc/passwd", "../../../../../../etc/passwd", ".env", "backend/app/config.py"):
        res = api.post("/api/documents/parse", json={"file_path": path}, headers=alice["headers"])
        assert "root:" not in res.text and "SECRET_KEY" not in res.text, path


# ── the platform owner's routes ──────────────────────────────────────────────────────────────────────────────

ADMIN_ROUTES = ["/api/events", "/api/voice/telemetry", "/api/proposals", "/api/patterns", "/api/reflections", "/api/implementations"]


@pytest.mark.parametrize("path", ADMIN_ROUTES)
def test_ordinary_accounts_cannot_open_platform_owner_routes(api, alice, path):
    assert alice["plan"] == "free"
    assert api.get(path, headers=alice["headers"]).status_code == 403
    assert api.get(path).status_code == 401                                        # not signed in at all


def test_the_platform_owner_can_open_them(api, boss):
    assert boss["plan"] == "owner"
    for path in ("/api/events", "/api/proposals"):
        assert api.get(path, headers=boss["headers"]).status_code == 200, path


def test_governance_actions_are_closed_to_ordinary_accounts(api, alice):
    for method, path in (("post", "/api/proposals/p1/approve"), ("post", "/api/implementations/i1/execute"),
                         ("post", "/api/implementations/i1/rollback")):
        assert getattr(api, method)(path, json={}, headers=alice["headers"]).status_code == 403, path


def test_nobody_can_make_themselves_owner_at_sign_up(api):
    res = api.post("/api/auth/register", json={"email": "mallory@example.com", "password": PASSWORD, "plan": "owner"})
    assert res.status_code == 201 and res.json()["user"]["plan"] == "free"


# ── sign-up controls ─────────────────────────────────────────────────────────────────────────────────────────

def test_auth_mode_is_public_and_tells_the_login_screen_what_to_do(api, monkeypatch):
    assert api.get("/api/auth/mode").json() == {"mode": "required", "login_required": True, "registration_open": True}
    monkeypatch.setattr(settings, "AUTH_MODE", "off")
    assert api.get("/api/auth/mode").json()["login_required"] is False


def test_closed_registration_blocks_new_accounts_but_not_existing_ones(api, alice, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", False)
    assert api.get("/api/auth/mode").json()["registration_open"] is False
    assert api.post("/api/auth/register", json={"email": "late@example.com", "password": PASSWORD}).status_code == 403
    assert api.post("/api/auth/login", json={"email": "alice@example.com", "password": PASSWORD}).status_code == 200


# ── the tools act as the user who asked ──────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_tools_create_and_find_tasks_for_the_run_owner_only():
    from backend.app.events.run_events import run_scope
    from backend.app.main import get_db_session
    from backend.app.tools.tool_executor import ToolExecutor
    from tools_b_support import run

    ex = ToolExecutor()
    with run_scope("user-aaa", "s-a"):
        made = await run(ex, "task_dispatcher", "create a task to review the pricing page and fix the typos")
    assert made["status"] == "success"
    task_id = made["task_id"]
    try:
        with get_db_session() as s:
            assert s.exec(select(Task).where(Task.task_id == task_id)).one().user_id == "user-aaa"
        with run_scope("user-bbb", "s-b"):
            other = await run(ex, "task_repair", f"Recover {task_id}")
        assert other["status"] == "error" and "No task" in other["error"]          # to Bob it does not exist
    finally:
        with get_db_session() as s:
            for t in s.exec(select(Task).where(Task.task_id == task_id)).all():
                s.delete(t)
            s.commit()


@pytest.mark.asyncio
async def test_a_tool_reads_only_the_run_owners_files(tmp_path, monkeypatch):
    from backend.app.events.run_events import run_scope
    from backend.app.security.sandbox import global_security_sandbox
    from backend.app.tools.impl import _common
    monkeypatch.setattr(global_security_sandbox, "workspace_dir", str(tmp_path / "workspace"))
    os.makedirs(tmp_path / "workspace", exist_ok=True)
    with run_scope("user-aaa"):
        mine = _common.workspace_dir()
        with open(os.path.join(mine, "notes.txt"), "w", encoding="utf-8") as fh:
            fh.write("aaa only")
        assert _common.resolve_readable("notes.txt") == os.path.realpath(os.path.join(mine, "notes.txt"))
        theirs = _common.workspace_dir("user-bbb")
        with pytest.raises(_common.ToolBlocked):
            _common.resolve_readable(os.path.join(theirs, "x.txt"))                 # another user's folder is outside this jail
        with pytest.raises(_common.ToolBlocked):
            _common.resolve_in_workspace("../user-bbb/x.txt")
    with run_scope("user-bbb"):
        assert _common.workspace_dir() != mine
        assert not os.path.exists(os.path.join(_common.workspace_dir(), "notes.txt"))


# ── data created before ownership existed ────────────────────────────────────────────────────────────────────

def test_an_old_database_gets_the_ownership_column_and_keeps_its_rows():
    from sqlalchemy import inspect, text
    from backend.app.models.schema_upgrade import upgrade_schema
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        for table in ("tasks", "agent_memories", "meetings", "reports", "research_runs"):
            conn.execute(text(f"CREATE TABLE {table} (id VARCHAR PRIMARY KEY, title VARCHAR)"))
            conn.execute(text(f"INSERT INTO {table} (id, title) VALUES ('1', 'old row')"))
    changed = upgrade_schema(engine)
    assert set(changed) == {"tasks", "agent_memories", "meetings", "reports", "research_runs"}
    with engine.begin() as conn:
        assert conn.execute(text("SELECT user_id FROM tasks")).scalar() == "local"      # old rows belong to the local owner
    assert all(any(c["name"] == "user_id" for c in inspect(engine).get_columns(t)) for t in changed)
    assert upgrade_schema(engine) == []                                                  # safe to run on every start


# ── what the dashboards report ───────────────────────────────────────────────────────────────────────────────

def test_memory_vault_statistics_describe_only_the_callers_memories(api, alice, bob):
    with Session(api.engine) as s:
        s.add(AgentMemory(agent_key="byte", session_id="s", content="Alice's private note about her startup", user_id=alice["id"]))
        s.add(AgentMemory(agent_key="byte", session_id="s", content="Bob's private note", user_id=bob["id"]))
        s.add(AgentMemory(agent_key="aria", session_id="s", content="Bob's second note", user_id=bob["id"]))
        s.commit()
    mine = api.get("/api/insights/memory", headers=alice["headers"]).json()
    assert mine["total"] == 1 and [m["snippet"] for m in mine["recent"]] == ["Alice's private note about her startup"]
    assert api.get("/api/insights/memory", headers=bob["headers"]).json()["total"] == 2
    assert "Alice" not in str(api.get("/api/insights/memory", headers=bob["headers"]).json())


def test_the_telemetry_stream_shares_other_peoples_activity_with_nobody_but_the_owner(api, alice, boss, monkeypatch):
    from backend.app.events.bus import global_event_bus

    class Logged:
        def dict(self):
            return {"event_type": "task.created", "payload": {"summary": "Created task TASK-9: 'Alice secret launch'"}}

    monkeypatch.setattr(global_event_bus, "history", [Logged()])
    token = lambda who: who["headers"]["Authorization"].split()[1]        # noqa: E731
    with api.websocket_connect(f"/ws/telemetry?token={token(alice)}") as ws:
        frame = ws.receive_json()
    assert frame["recent_events"] == [] and "secret launch" not in str(frame) and frame["active_connections"] is None
    with api.websocket_connect(f"/ws/telemetry?token={token(boss)}") as ws:
        assert "secret launch" in str(ws.receive_json()["recent_events"])
    with pytest.raises(Exception):
        with api.websocket_connect("/ws/telemetry") as ws:                  # not signed in: refused
            ws.receive_json()


# ── shared stores that used to mix everyone's text together ──────────────────────────────────────────────────

def test_knowledge_items_are_private_to_their_author_but_platform_items_are_shared(api, alice, bob):
    from backend.app.models.entities import PLATFORM_OWNER, KnowledgeItem
    with Session(api.engine) as s:
        s.add(KnowledgeItem(title="Alice note", claim="c", content="Alice confidential pricing strategy", user_id=alice["id"]))
        s.add(KnowledgeItem(title="Bob note", claim="c", content="Bob confidential hiring strategy", user_id=bob["id"]))
        s.add(KnowledgeItem(title="Public fact", claim="c", content="Public strategy reference from the platform", user_id=PLATFORM_OWNER))
        s.commit()
    seen = lambda who: sorted(i["title"] for i in api.get("/api/knowledge", params={"q": "strategy"}, headers=who["headers"]).json()["items"])  # noqa: E731
    assert seen(alice) == ["Alice note", "Public fact"]
    assert seen(bob) == ["Bob note", "Public fact"]
    assert api.get("/api/insights/memory", headers=alice["headers"]).json()["knowledge_items"] == 2


def test_the_local_owners_searches_are_not_shown_to_accounts(api, alice):
    """Seen live: a brand-new account's Memory Vault listed "Quick Search: Can you tell me whether I can run my model
    locally", a web search the owner ran before accounts existed (stored as "local", which was treated as shared)."""
    from backend.app.models.entities import KnowledgeItem
    with Session(api.engine) as s:
        s.add(KnowledgeItem(title="Quick Search: Can you tell me whether I can run my model locally", claim="c",
                            content="To determine if you can run your model locally ...", source="Web Search", user_id="local"))
        s.commit()
    items = api.get("/api/knowledge", params={"q": ""}, headers=alice["headers"]).json()["items"]
    assert not any("run my model locally" in i["title"] for i in items)
    assert api.get("/api/insights/memory", headers=alice["headers"]).json()["knowledge_items"] == 0


def test_the_local_owner_still_sees_their_own_and_the_platforms_knowledge(api):
    from backend.app.knowledge.manager import global_knowledge_manager
    from backend.app.models.entities import PLATFORM_OWNER, KnowledgeItem
    marker = "zqx-local-owner-note"
    with Session(api.engine) as s:
        s.add(KnowledgeItem(title="mine", claim="c", content=f"{marker} local", user_id="local"))
        s.add(KnowledgeItem(title="platform", claim="c", content=f"{marker} platform", user_id=PLATFORM_OWNER))
        s.add(KnowledgeItem(title="someone else", claim="c", content=f"{marker} other", user_id="user-zzz"))
        s.commit()
        titles = sorted(i.title for i in global_knowledge_manager.query_knowledge(s, marker, user_id="local", limit=10))
    assert titles == ["mine", "platform"]


def test_old_background_routine_knowledge_moves_to_the_platform_and_searches_stay_private(tmp_path):
    from sqlalchemy import create_engine, text

    from backend.app.models.schema_upgrade import separate_platform_knowledge
    eng = create_engine(f"sqlite:///{tmp_path / 'k.db'}")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE knowledge_items (id INTEGER PRIMARY KEY, source VARCHAR, user_id VARCHAR)"))
        c.execute(text("INSERT INTO knowledge_items (source, user_id) VALUES ('Background routine (tool-backed)', 'local'), "
                       "('Web Search', 'local'), ('Background routine (tool-backed)', 'user-a')"))
    assert separate_platform_knowledge(eng) == 1
    assert separate_platform_knowledge(eng) == 0                                  # runs once in effect
    with eng.begin() as c:
        rows = c.execute(text("SELECT source, user_id FROM knowledge_items ORDER BY id")).all()
    assert rows == [("Background routine (tool-backed)", "platform"), ("Web Search", "local"),
                    ("Background routine (tool-backed)", "user-a")]


@pytest.mark.asyncio
async def test_what_an_agent_writes_to_knowledge_is_not_readable_by_other_users():
    from backend.app.events.run_events import run_scope
    from backend.app.main import get_db_session
    from backend.app.models.entities import KnowledgeItem
    from backend.app.tools.tool_executor import ToolExecutor
    from tools_b_support import run
    ex = ToolExecutor()
    marker = "zqx-private-launch-date-march-9"
    try:
        with run_scope("user-aaa", "s-a"):
            await run(ex, "knowledge_writer", f"Remember: {marker}", agent="aria")
        with run_scope("user-bbb", "s-b"):
            other = await run(ex, "knowledge_retriever", marker, agent="aria")
        with run_scope("user-aaa", "s-a"):
            mine = await run(ex, "knowledge_retriever", marker, agent="aria")
        assert other["items_found"] == 0 and marker not in str(other)
        assert mine["items_found"] == 1
    finally:
        with get_db_session() as s:
            for item in s.exec(select(KnowledgeItem).where(KnowledgeItem.content.contains(marker))).all():
                s.delete(item)
            s.commit()


@pytest.mark.asyncio
async def test_the_platform_event_log_tool_is_for_the_platform_owner():
    from backend.app.events.run_events import run_scope
    from backend.app.tools.tool_executor import ToolExecutor
    from tools_b_support import run
    ex = ToolExecutor()
    with run_scope("user-aaa", "s-a"):
        denied = await run(ex, "event_listener", "recent events", agent="atlas")
    assert denied["status"] == "blocked" and "recent_events" not in denied
    with run_scope("boss", "s-b", is_admin=True):
        assert (await run(ex, "event_listener", "recent events", agent="atlas"))["status"] == "success"
    with run_scope("local", "s-c", is_admin=True):
        assert (await run(ex, "event_listener", "recent events", agent="atlas"))["status"] == "success"
