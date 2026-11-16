"""A reply is attributed to whoever wrote it, never to a specialist who is only being recommended."""
import pytest

from backend.app.api.routes import converse_with_maya
from backend.app.sessions import global_session_manager


@pytest.mark.asyncio
async def test_a_recommendation_is_spoken_by_maya_even_though_it_routes_to_the_specialist():
    sid = "sess_speaker_attribution"
    try:
        res = await converse_with_maya({"message": "Check GPU status", "session_id": sid})
        assert res["speaker"] == "Maya" and res["speaker_key"] == "maya"
        assert res["routed_to"] == "byte"                                    # the suggestion, kept for the UI's Connect button
        assert [a["agent_key"] for a in res["recommended_agents"]] == ["byte"]
    finally:
        global_session_manager.reset_session(sid)
