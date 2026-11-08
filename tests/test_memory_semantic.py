"""Agent memory: real vector search, honest fallback, no fabricated vectors."""
import hashlib
import math
import re

import pytest
from qdrant_client import QdrantClient
from sqlmodel import Session, SQLModel, create_engine

from backend.app.memory import embeddings
from backend.app.memory.manager import MultiTierMemoryManager
from backend.app.models.entities import AgentMemory


class HashEmbedder:
    """Deterministic bag-of-words embedder: shared words => higher cosine similarity."""
    name = "test:hash"
    dim = 384

    def embed(self, texts):
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for tok in re.findall(r"[a-z0-9]+", t.lower()):
                v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % self.dim] += 1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / norm for x in v])
        return out


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


@pytest.fixture(autouse=True)
def _restore_provider():
    yield
    embeddings.set_embedding_provider(None)


def _mgr(embedder=HashEmbedder()):
    return MultiTierMemoryManager(qdrant_client=QdrantClient(":memory:"), embedder=embedder)


def test_semantic_search_ranks_relevant_memory_first(db):
    m = _mgr()
    m.store_memory(db, "byte", "s1", "The GPU temperature reached 83 degrees during training")
    m.store_memory(db, "byte", "s1", "User prefers dark mode and short answers")
    m.store_memory(db, "byte", "s1", "Quarterly budget review is scheduled for Friday")

    hits = m.search_memories(db, "byte", "what was the gpu temperature", limit=3)

    assert m.last_search_mode == "semantic"
    assert "GPU temperature" in hits[0].content


def test_search_is_scoped_to_the_agent(db):
    m = _mgr()
    m.store_memory(db, "byte", "s1", "gpu temperature is high")
    m.store_memory(db, "warren", "s1", "gpu stocks rallied this week")

    hits = m.search_memories(db, "warren", "gpu", limit=5)

    assert [h.agent_key for h in hits] == ["warren"]


def test_without_embedder_search_falls_back_to_recency_and_says_so(db):
    embeddings.set_embedding_provider(None)
    m = MultiTierMemoryManager(qdrant_client=QdrantClient(":memory:"), embedder=None)
    first = m.store_memory(db, "byte", "s1", "older note about apples")
    second = m.store_memory(db, "byte", "s1", "newer note about oranges")

    hits = m.search_memories(db, "byte", "apples", limit=5)

    assert m.last_search_mode == "recency"
    assert [h.id for h in hits] == [second.id, first.id]


def test_without_embedder_no_vector_is_fabricated(db):
    embeddings.set_embedding_provider(None)
    m = MultiTierMemoryManager(qdrant_client=QdrantClient(":memory:"), embedder=None)

    mem = m.store_memory(db, "byte", "s1", "note")

    assert mem.vector_id is None


def test_empty_query_returns_recent_memories(db):
    m = _mgr()
    m.store_memory(db, "byte", "s1", "alpha")
    last = m.store_memory(db, "byte", "s1", "beta")

    hits = m.search_memories(db, "byte", "", limit=1)

    assert m.last_search_mode == "recency"
    assert hits[0].id == last.id


def test_reindex_embeds_rows_that_were_saved_without_vectors(db):
    embeddings.set_embedding_provider(None)
    offline = MultiTierMemoryManager(qdrant_client=QdrantClient(":memory:"), embedder=None)
    mem = offline.store_memory(db, "byte", "s1", "gpu temperature spiked overnight")
    assert db.get(AgentMemory, mem.id).vector_id is None

    online = _mgr()
    assert online.reindex(db) == 1
    assert db.get(AgentMemory, mem.id).vector_id is not None
    assert online.search_memories(db, "byte", "gpu temperature")[0].id == mem.id
    assert online.last_search_mode == "semantic"


def test_rebuild_reindexes_rows_whose_vector_id_points_nowhere(db):
    """Legacy rows carry a vector_id from the old random-vector collection; rebuild must embed them for real."""
    stale = AgentMemory(agent_key="byte", session_id="s", content="[emotion: calm] gpu temperature spiked", vector_id="legacy-id")
    db.add(stale)
    db.commit()

    m = _mgr()
    assert m.reindex(db) == 0                      # default mode trusts vector_id and skips it
    assert m.reindex(db, rebuild=True) == 1        # rebuild does not
    assert db.get(AgentMemory, stale.id).vector_id != "legacy-id"
    assert m.reindex(db, rebuild=True) == 0        # idempotent: now present in the store
    assert m.search_memories(db, "byte", "gpu temperature")[0].id == stale.id


def test_emotion_tag_is_not_embedded():
    from backend.app.memory.manager import embedding_text
    assert embedding_text("[emotion: enthusiastic] Great news about the GPU") == "Great news about the GPU"
    assert embedding_text(None) == ""
