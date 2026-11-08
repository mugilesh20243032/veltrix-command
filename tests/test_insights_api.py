"""Dashboards must show real values: counts come from the data, components from live engine state."""
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from backend.app.api.routes import get_session
from backend.app.main import app
from backend.app.memory import embeddings
from backend.app.memory.manager import global_memory_manager
from backend.app.models.entities import AgentMemory, KnowledgeItem


@pytest.fixture
def client(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    def override():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    # no real Qdrant / embedding model in unit tests
    monkeypatch.setattr(global_memory_manager, "status", lambda: {"engine": "Qdrant", "reachable": True, "collection": "agent_memories_v2", "points": 3})
    embeddings.set_embedding_provider(None)
    c = TestClient(app)
    c.engine = engine
    yield c
    app.dependency_overrides.pop(get_session, None)
    embeddings.set_embedding_provider(None)


def _memory(session, agent, content, indexed):
    session.add(AgentMemory(agent_key=agent, session_id="s", content=content, vector_id=str(uuid.uuid4()) if indexed else None,
                            created_at=datetime.now(timezone.utc)))


def test_memory_stats_are_computed_from_the_data(client):
    with Session(client.engine) as s:
        for i in range(3):
            _memory(s, "byte", f"indexed {i}", True)
        _memory(s, "nova", "not indexed", False)
        s.add(KnowledgeItem(title="t", claim="c", content="x"))
        s.commit()

    data = client.get("/api/insights/memory").json()

    assert data["total"] == 4 and data["indexed"] == 3
    assert data["index_percent"] == 75.0
    assert data["knowledge_items"] == 1
    assert len(data["recent"]) == 4 and {"agent_key", "snippet", "indexed"} <= set(data["recent"][0])
    assert data["vector"]["points"] == 3 and data["vector"]["metric"] == "cosine"
    assert data["vector"]["embeddings"]["available"] is False   # honest: no embedder in this environment


def test_empty_memory_reports_zero_not_a_fake_percentage(client):
    data = client.get("/api/insights/memory").json()
    assert data["total"] == 0 and data["index_percent"] == 0.0 and data["recent"] == []


def test_runtime_report_reflects_configuration(client, monkeypatch):
    from backend.app.config import settings
    monkeypatch.setattr(settings, "TTS_ENGINE", "browser")

    data = client.get("/api/insights/runtime").json()

    assert data["tts"]["engine"] == "browser" and data["tts"]["voices"] == 0 and data["tts"]["loaded"] is False
    assert data["database"] == {"dialect": "sqlite", "reachable": True}
    assert data["stt"]["model"] and "loaded" in data["stt"]
    assert {"provider", "model", "host", "fallback_count", "last_completion_source"} <= set(data["llm"])
    assert data["vector"]["reachable"] is True
    assert isinstance(data["telemetry"]["ws_clients"], int)


def test_runtime_report_kokoro_voice_count(client, monkeypatch):
    from backend.app.config import settings
    monkeypatch.setattr(settings, "TTS_ENGINE", "kokoro")
    data = client.get("/api/insights/runtime").json()
    assert data["tts"]["engine"] == "kokoro" and data["tts"]["model"] == "Kokoro-82M" and data["tts"]["voices"] == 38


def test_stale_vector_ids_do_not_count_as_indexed(client, monkeypatch):
    """Rows whose vector_id points into the abandoned random-vector collection must not inflate the stat."""
    monkeypatch.setattr(global_memory_manager, "status", lambda: {"engine": "Qdrant", "reachable": True, "collection": "agent_memories_v2", "points": 1})
    with Session(client.engine) as s:
        for i in range(4):
            _memory(s, "byte", f"legacy {i}", True)    # all carry a vector_id, but the store holds just 1 vector
        s.commit()

    data = client.get("/api/insights/memory").json()

    assert data["indexed"] == 1 and data["index_percent"] == 25.0
