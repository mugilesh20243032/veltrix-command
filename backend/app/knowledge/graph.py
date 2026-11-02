import logging
from typing import List, Dict, Any, Optional
from sqlmodel import Session, select
from backend.app.models.entities import KnowledgeGraphEdge

logger = logging.getLogger(__name__)

class KnowledgeGraphManager:
    """
    Lightweight Knowledge Graph manager for storing subject-predicate-object relations
    (e.g., Gemini 1.5 Pro -> successor_of -> Gemini 1.0; Aria -> created -> Research Report).
    """

    def add_edge(
        self,
        session: Session,
        subject_id: str,
        subject_name: str,
        predicate: str,
        object_id: str,
        object_name: str,
        confidence: float = 1.0
    ) -> KnowledgeGraphEdge:
        edge = KnowledgeGraphEdge(
            subject_id=subject_id,
            subject_name=subject_name,
            predicate=predicate,
            object_id=object_id,
            object_name=object_name,
            confidence=confidence
        )
        session.add(edge)
        session.commit()
        session.refresh(edge)
        return edge

    def query_relations(self, session: Session, entity_name: str, limit: int = 10) -> List[KnowledgeGraphEdge]:
        entity_lower = entity_name.lower()
        statement = select(KnowledgeGraphEdge).where(
            (KnowledgeGraphEdge.subject_name.ilike(f"%{entity_lower}%")) |
            (KnowledgeGraphEdge.object_name.ilike(f"%{entity_lower}%"))
        ).limit(limit)
        return session.exec(statement).all()

global_knowledge_graph = KnowledgeGraphManager()
