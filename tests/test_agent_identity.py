"""'Who are you / what do you do' is answered from the agent's own definition, and the background loop saves only what tools returned."""
import pytest

from backend.app.agents.identity import identity_reply, is_identity_question
from backend.app.agents.registry import global_agent_registry
from backend.app.tools.registry import get_spec


@pytest.fixture(autouse=True)
def registry():
    global_agent_registry.load_definitions()


@pytest.mark.parametrize("text", [
    "Hi Atlas, what do you monitor?", "who are you", "Who are you?", "What can you do?", "what do you handle", "introduce yourself",
    "What is your role?", "hey, what can you help me with?", "tell me about yourself", "how can you help me", "What are you good at?",
])
def test_these_are_introduction_requests(text):
    assert is_identity_question(text)


@pytest.mark.parametrize("text", [
    "What do you think about GPU prices?", "Check my GPU status", "Scan svc/ for secrets", "How is the system health right now?",
    "What can you tell me about the Linux Foundation and its history over the last twenty years in detail?", "", "   ",
])
def test_these_are_real_requests_and_go_through_the_normal_pipeline(text):
    assert not is_identity_question(text)


def test_atlas_describes_exactly_what_it_is():
    reply = identity_reply("atlas")
    assert reply.startswith("I'm Atlas, the Operations & Health Monitoring Specialist.")
    assert "health monitoring, anomaly detection and telemetry tracking" in reply
    for tool in ("system_telemetry", "event_listener", "node_health_checker"):
        assert get_spec(tool).label in reply
    for foreign in ("AI model", "geopolitical", "open-source", "stock", "music"):     # what the model said when it drifted
        assert foreign.lower() not in reply.lower()


@pytest.mark.parametrize("key", sorted(k for k in global_agent_registry.definitions if k != "maya") or ["atlas"])
def test_every_agent_can_introduce_itself_truthfully(key):
    d = global_agent_registry.get_agent_definition(key)
    reply = identity_reply(key)
    assert d["name"] in reply and d["role"] in reply
    for tool in d.get("tools") or []:
        assert get_spec(tool).label in reply, f"{key} does not mention its tool {tool}"
    assert "[" not in reply and "{" not in reply                  # plain sentences, ready to be read aloud


def test_an_unknown_agent_has_no_introduction():
    assert identity_reply("nobody") is None


@pytest.mark.asyncio
async def test_the_pipeline_answers_from_the_definition_without_the_model_or_any_tool(monkeypatch):
    from backend.app.api.routes import SESSION_CONNECTED_AGENTS, converse_with_maya
    from backend.app.services.llm_provider import global_llm_provider
    from backend.app.sessions import global_session_manager

    async def no_model(*a, **k):
        raise AssertionError("the model must not be asked who an agent is")
    monkeypatch.setattr(global_llm_provider, "generate", no_model)
    sid = "sess_identity_pipeline"
    SESSION_CONNECTED_AGENTS[sid] = "atlas"
    try:
        res = await converse_with_maya({"message": "Hi Atlas, what do you monitor?", "session_id": sid})
        assert res["speaker_key"] == "atlas" and res["tools_ran"] == []
        assert res["message"] == identity_reply("atlas")
    finally:
        global_session_manager.reset_session(sid)


# ── the background loop ────────────────────────────────────────────────────────────────────────────────────────

def test_a_background_routine_counts_only_when_a_tool_really_returned_data():
    from backend.app.agents.background_scheduler import grounding
    assert grounding(None) == (False, None)
    assert grounding({}) == (False, None)
    assert grounding({"web_search": {"status": "no_results"}, "live_news_aggregator": {"status": "unavailable"}}) == (False, None)
    ok, url = grounding({"web_search": {"status": "success", "results": [{"title": "T", "url": "https://example.org/a?b=1"}]}})
    assert ok and url == "https://example.org/a?b=1"
    assert grounding({"system_telemetry": {"status": "success", "telemetry": {"cpu_percent": 4}}}) == (True, None)   # real data, no link


@pytest.mark.asyncio
async def test_the_autonomous_loop_does_not_start_unless_switched_on(monkeypatch):
    from backend.app.agents.background_scheduler import BackgroundSchedulerEngine
    from backend.app.config import settings
    monkeypatch.setattr(settings, "BACKGROUND_ROUTINES_ENABLED", False)
    engine = BackgroundSchedulerEngine(interval_seconds=1)
    await engine.start(lambda: None)
    assert engine._task is None and engine._running is False
    monkeypatch.setattr(settings, "BACKGROUND_ROUTINES_ENABLED", True)
    await engine.start(lambda: None)
    try:
        assert engine._task is not None and engine._running is True
    finally:
        await engine.stop()


def test_the_loop_is_off_by_default():
    from backend.app.config import Settings
    import os
    os.environ.pop("BACKGROUND_ROUTINES_ENABLED", None)
    assert Settings().BACKGROUND_ROUTINES_ENABLED is False
