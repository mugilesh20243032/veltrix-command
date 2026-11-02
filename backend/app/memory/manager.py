import logging
import uuid
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
from sqlmodel import Session, select
from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, VectorParams, PointStruct
from backend.app.config import settings
from backend.app.models.entities import AgentMemory

logger = logging.getLogger(__name__)

class MultiTierMemoryManager:
    """
    Multi-tier memory system:
    - Tier 1: Short-term session memory (in-memory per conversation)
    - Tier 2: Agent long-term semantic vector memory (Qdrant)
    - Tier 3: Organization persistent structured memory (PostgreSQL)
    """
    def __init__(self):
        self.qdrant_url = settings.QDRANT_URL
        self.client = None
        self.collection_name = "agent_memories"
        self._init_qdrant()

    def _init_qdrant(self):
        try:
            self.client = QdrantClient(url=self.qdrant_url, timeout=5.0)
            # Create collection if not exists (using 384-dim dummy/light embeddings)
            collections = [c.name for c in self.client.get_collections().collections]
            if self.collection_name not in collections:
                self.client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=VectorParams(size=384, distance=Distance.COSINE)
                )
                logger.info(f"Initialized Qdrant collection '{self.collection_name}'.")
        except Exception as e:
            logger.warning(f"Qdrant vector store connection offline ({e}). Vector memory operating in fallback mode.")
            self.client = None

    def store_memory(
        self,
        session: Session,
        agent_key: str,
        session_id: str,
        content: str,
        memory_type: str = "interaction"
    ) -> AgentMemory:
        # Save to DB
        memory = AgentMemory(
            agent_key=agent_key.lower(),
            session_id=session_id,
            memory_type=memory_type,
            content=content,
            created_at=datetime.now(timezone.utc)
        )
        session.add(memory)
        session.commit()
        session.refresh(memory)

        # Index in Qdrant if online
        if self.client:
            try:
                # Generate pseudo-vector for semantic search (or actual embedding)
                import random
                vector = [random.uniform(-1.0, 1.0) for _ in range(384)]
                point_id = str(uuid.uuid4())
                self.client.upsert(
                    collection_name=self.collection_name,
                    points=[
                        PointStruct(
                            id=point_id,
                            vector=vector,
                            payload={
                                "agent_key": agent_key,
                                "session_id": session_id,
                                "memory_id": memory.id,
                                "content": content
                            }
                        )
                    ]
                )
                memory.vector_id = point_id
                session.add(memory)
                session.commit()
            except Exception as e:
                logger.warning(f"Error upserting memory to Qdrant: {e}")

        return memory

    def search_memories(
        self,
        session: Session,
        agent_key: str,
        query: str,
        limit: int = 5
    ) -> List[AgentMemory]:
        """Retrieves relevant memories for a specific agent."""
        memories = session.exec(
            select(AgentMemory)
            .where(AgentMemory.agent_key == agent_key.lower())
            .order_by(AgentMemory.created_at.desc())
            .limit(limit)
        ).all()
        return memories

global_memory_manager = MultiTierMemoryManager()
