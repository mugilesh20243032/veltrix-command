import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from backend.app.main import app
from backend.app.agents.registry import global_agent_registry
from backend.app.meetings.council import global_council_engine
from backend.app.memory.manager import global_memory_manager
from backend.app.voice.engine import global_voice_engine

@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c

def test_full_38_agent_roster_loading():
    defs = global_agent_registry.load_definitions()
    assert len(defs) >= 35, f"Expected 35+ agents, loaded {len(defs)}"
    assert "maya" in defs
    assert "nova" in defs
    assert "warren" in defs
    assert "tara" in defs
    assert "sage" in defs
    assert "strategist" in defs

@pytest.mark.asyncio
async def test_council_meeting_and_daily_briefing():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)

    with Session(engine) as session:
        meeting = await global_council_engine.conduct_weekly_council(session, topic="AI Council Strategic Alignment")
        assert meeting.title.startswith("Weekly AI Council:")
        assert len(meeting.transcript) > 0
        assert len(meeting.action_items) > 0

        report = await global_council_engine.generate_daily_briefing(session)
        assert report.report_type == "DAILY_BRIEFING"
        assert "Global News Highlights" in report.content

def test_voice_engine_stt_tts():
    audio_bytes = b"RIFF\x24\x00\x00\x00WAVEfmt "
    text = global_voice_engine.transcribe(audio_bytes)
    assert isinstance(text, str)

    synth_audio = global_voice_engine.synthesize("Welcome to the Autonomous AI Organization")
    assert len(synth_audio) > 0

def test_council_api_endpoints(client):
    res_meet = client.get("/api/council/meetings")
    assert res_meet.status_code == 200

    res_rep = client.get("/api/reports/daily")
    assert res_rep.status_code == 200

def test_memory_api_endpoints(client):
    res_mem = client.get("/api/memory/maya")
    assert res_mem.status_code == 200
