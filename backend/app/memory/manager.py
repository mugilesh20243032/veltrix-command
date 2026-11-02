import logging
import time
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, FieldCondition, Filter, MatchValue, PointStruct, VectorParams
from sqlmodel import Session, select

from backend.app.config import settings
from backend.app.memory.embeddings import EMBEDDING_DIM, EmbeddingProvider, get_embedding_provider
from backend.app.models.entities import AgentMemory

logger = logging.getLogger(__name__)

# v1 ("agent_memories") was filled with random vectors and never queried. Real embeddings go to a
# new collection so the old points can never be returned as if they were meaningful.
MEMORY_COLLECTION = "agent_memories_v2"


class MultiTierMemoryManager:
    """
    Multi-tier memory system:
    - Tier 1: Short-term session memory (in-memory per conversation)
    - Tier 2: Agent long-term semantic vector memory (Qdrant, real local embeddings)
    - Tier 3: Organization persistent structured memory (SQL)

    Semantic search needs both a reachable Qdrant and an embedding provider. If either is missing,
    search_memories falls back to most-recent-first and records that in `last_search_mode`.
    """

    RECONNECT_COOLDOWN_SECONDS = 60.0

    def __init__(
        self,
        qdrant_client: Optional[QdrantClient] = None,
        embedder: Optional[EmbeddingProvider] = None,
        collection_name: str = MEMORY_COLLECTION,
    ):
        self.collection_name = collection_name
        self._client = qdrant_client
        self._embedder = embedder
        self._last_failure = 0.0
        self._collection_ready = False
        self.last_search_mode = "none"  # "semantic" | "recency" | "none"

    # -- infrastructure ---------------------------------------------------------------------

    def _get_embedder(self) -> Optional[EmbeddingProvider]:
        return self._embedder or get_embedding_provider()

    def _get_client(self) -> Optional[QdrantClient]:
        """Connect lazily; after a failure stay offline for a cooldown instead of retrying per call."""
        if self._client is not None:
            return self._client
        if time.monotonic() - self._last_failure < self.RECONNECT_COOLDOWN_SECONDS and self._last_failure:
            return None
        try:
            client = QdrantClient(url=settings.QDRANT_URL, timeout=5.0, check_compatibility=False)
            client.get_collections()
            self._client = client
        except Exception as exc:
            logger.warning("Qdrant offline (%s). Vector memory disabled; search falls back to recency.", exc)
            self._last_failure = time.monotonic() or 1e-9
            return None
        return self._client

    def _ensure_collection(self, client: QdrantClient) -> None:
        if self._collection_ready:
            return
        existing = {c.name for c in client.get_collections().collections}
        if self.collection_name not in existing:
            client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(size=EMBEDDING_DIM, distance=Distance.COSINE),
            )
            logger.info("Created Qdrant collection '%s' (%d-d cosine).", self.collection_name, EMBEDDING_DIM)
        self._collection_ready = True

    # -- API --------------------------------------------------------------------------------

    def store_memory(
        self,
        session: Session,
        agent_key: str,
        session_id: str,
        content: str,
        memory_type: str = "interaction",
    ) -> AgentMemory:
        memory = AgentMemory(
            agent_key=agent_key.lower(),
            session_id=session_id,
            memory_type=memory_type,
            content=content,
            created_at=datetime.now(timezone.utc),
        )
        session.add(memory)
        session.commit()
        session.refresh(memory)

        self._index(session, memory)
        return memory

    def _index(self, session: Session, memory: AgentMemory) -> bool:
        """Embed and upsert one memory. Returns False (and indexes nothing) if embeddings or Qdrant
        are unavailable; the SQL row is already saved and can be indexed later by `reindex`."""
        embedder = self._get_embedder()
        client = self._get_client()
        if embedder is None or client is None:
            return False
        try:
            self._ensure_collection(client)
            vector = embedder.embed([memory.content])[0]
            point_id = str(uuid.uuid4())
            client.upsert(
                collection_name=self.collection_name,
                points=[PointStruct(
                    id=point_id,
                    vector=vector,
                    payload={"agent_key": memory.agent_key, "session_id": memory.session_id, "memory_id": memory.id},
                )],
            )
            memory.vector_id = point_id
            session.add(memory)
            session.commit()
            return True
        except Exception as exc:
            logger.warning("Could not index memory %s in Qdrant: %s", memory.id, exc)
            return False

    def search_memories(self, session: Session, agent_key: str, query: str, limit: int = 5) -> List[AgentMemory]:
        """Most relevant memories for an agent. Semantic when possible, otherwise newest first."""
        agent_key = agent_key.lower()
        if query and query.strip():
            hits = self._semantic_ids(agent_key, query, limit)
            if hits:
                rows = {
                    m.id: m
                    for m in session.exec(select(AgentMemory).where(AgentMemory.id.in_(hits))).all()
                }
                ordered = [rows[i] for i in hits if i in rows]
                if ordered:
                    self.last_search_mode = "semantic"
                    return ordered

        self.last_search_mode = "recency"
        return session.exec(
            select(AgentMemory)
            .where(AgentMemory.agent_key == agent_key)
            .order_by(AgentMemory.created_at.desc())
            .limit(limit)
        ).all()

    def _semantic_ids(self, agent_key: str, query: str, limit: int) -> List[str]:
        embedder = self._get_embedder()
        client = self._get_client()
        if embedder is None or client is None:
            return []
        try:
            self._ensure_collection(client)
            result = client.query_points(
                collection_name=self.collection_name,
                query=embedder.embed([query])[0],
                query_filter=Filter(must=[FieldCondition(key="agent_key", match=MatchValue(value=agent_key))]),
                limit=limit,
                with_payload=True,
            )
            return [p.payload["memory_id"] for p in result.points if p.payload and "memory_id" in p.payload]
        except Exception as exc:
            logger.warning("Semantic memory search failed (%s); falling back to recency.", exc)
            return []

    def reindex(self, session: Session, batch_size: int = 64) -> int:
        """Embed every AgentMemory row that has no vector in the current collection. Returns the count."""
        embedder, client = self._get_embedder(), self._get_client()
        if embedder is None or client is None:
            raise RuntimeError("reindex needs both an embedding provider and a reachable Qdrant")
        self._ensure_collection(client)
        pending = session.exec(select(AgentMemory).where(AgentMemory.vector_id == None)).all()  # noqa: E711
        done = 0
        for i in range(0, len(pending), batch_size):
            chunk = pending[i:i + batch_size]
            vectors = embedder.embed([m.content for m in chunk])
            points = []
            for m, vec in zip(chunk, vectors):
                pid = str(uuid.uuid4())
                points.append(PointStruct(id=pid, vector=vec, payload={
                    "agent_key": m.agent_key, "session_id": m.session_id, "memory_id": m.id}))
                m.vector_id = pid
                session.add(m)
            client.upsert(collection_name=self.collection_name, points=points)
            session.commit()
            done += len(chunk)
        return done


global_memory_manager = MultiTierMemoryManager()
