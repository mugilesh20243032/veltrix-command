"""The knowledge graph, stored in PostgreSQL (table knowledge_graph_edges): subject - predicate - object relations.

Two kinds of rows live side by side:
  * registry rows (id starts with "registry:") describe the platform itself - which agent belongs to which department,
    what it can do, which tools it has. They are derived from the agent definitions, so there is no second copy to keep
    in step: every start-up replaces them wholesale.
  * everything else is knowledge added at run time with add_edge (research findings, user facts) and is never touched
    by the registry sync.
"""
import hashlib
import logging
import re
from typing import Any, Dict, List, Mapping, Tuple

from sqlalchemy import func, or_
from sqlmodel import Session, select
from backend.app.models.entities import KnowledgeGraphEdge

logger = logging.getLogger(__name__)

REGISTRY_PREFIX = "registry:"

# Words that describe the question, not the thing asked about. "What does the knowledge graph contain?" has no subject
# left after these are removed, so it is answered with an overview instead of a search for the word "contain".
_QUESTION_WORDS = frozenset(
    "what whats does do did the a an is are was were of in on for to and or me my us our you your it its this that these those "
    "knowledge graph graphs contain contains contained hold holds have has show shows list lists view display tell about find "
    "search query lookup look up get give which who how any all know relation relations relationship relationships related "
    "node nodes entity entities edge edges with from please can could would should".split())


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def _edge_id(subject_id: str, predicate: str, object_id: str) -> str:
    return REGISTRY_PREFIX + hashlib.sha1(f"{subject_id}|{predicate}|{object_id}".encode("utf-8")).hexdigest()[:32]


def registry_edges(definitions: Mapping[str, Mapping[str, Any]]) -> List[Tuple[str, str, str, str, str]]:
    """(subject_id, subject_name, predicate, object_id, object_name) for everything the agent definitions say."""
    edges: Dict[str, Tuple[str, str, str, str, str]] = {}

    def add(sid: str, sname: str, pred: str, oid: str, oname: str) -> None:
        edges[_edge_id(sid, pred, oid)] = (sid, sname, pred, oid, oname)

    for key, data in definitions.items():
        agent_id, name = f"agent:{key.lower()}", data.get("name") or key.capitalize()
        if data.get("department"):
            add(agent_id, name, "belongs_to", f"department:{_slug(data['department'])}", data["department"])
        if data.get("role"):
            add(agent_id, name, "has_role", f"role:{_slug(data['role'])}", data["role"])
        for cap in data.get("capabilities") or []:
            add(agent_id, name, "has_capability", f"capability:{_slug(cap)}", str(cap).lower())
        for tool in data.get("tools") or []:
            add(agent_id, name, "has_tool", f"tool:{_slug(tool)}", str(tool).lower())
        for phrase in data.get("routing_keywords") or []:
            add(agent_id, name, "good_for", f"usecase:{_slug(phrase)}", str(phrase).lower())
    return list(edges.values())


class KnowledgeGraphManager:
    """Subject-predicate-object relations (e.g. Gemini 1.5 Pro -> successor_of -> Gemini 1.0; Byte -> has_tool -> vram)."""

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

    # ── the platform's own structure ─────────────────────────────────────────────────────────────────────────

    def sync_registry(self, session: Session, definitions: Mapping[str, Mapping[str, Any]]) -> int:
        """Replace the registry rows with what the agent definitions say now. Idempotent; run-time knowledge is untouched."""
        wanted = registry_edges(definitions)
        session.query(KnowledgeGraphEdge).filter(KnowledgeGraphEdge.id.like(f"{REGISTRY_PREFIX}%")).delete(synchronize_session=False)
        for sid, sname, pred, oid, oname in wanted:
            session.add(KnowledgeGraphEdge(id=_edge_id(sid, pred, oid), subject_id=sid, subject_name=sname, predicate=pred,
                                           object_id=oid, object_name=oname, confidence=1.0))
        session.commit()
        return len(wanted)

    def ensure_registry(self, session: Session, definitions: Mapping[str, Mapping[str, Any]]) -> None:
        """Seed the registry rows if start-up has not (a fresh test database, a first run)."""
        present = session.query(func.count(KnowledgeGraphEdge.id)).filter(KnowledgeGraphEdge.id.like(f"{REGISTRY_PREFIX}%")).scalar()
        if not present and definitions:
            self.sync_registry(session, definitions)

    # ── reading ──────────────────────────────────────────────────────────────────────────────────────────────

    @staticmethod
    def terms(text: str) -> List[str]:
        seen: List[str] = []
        for word in re.findall(r"[\w.+-]{3,}", text.lower()):
            if word not in _QUESTION_WORDS and word not in seen:
                seen.append(word)
        return seen[:6]

    def search(self, session: Session, text: str, limit: int = 25) -> Dict[str, Any]:
        """Relations that mention any meaningful word of `text`; with no such word, an overview of what the graph holds."""
        terms = self.terms(text)
        total = session.query(func.count(KnowledgeGraphEdge.id)).scalar() or 0
        if not terms:
            by_predicate = dict(session.query(KnowledgeGraphEdge.predicate, func.count(KnowledgeGraphEdge.id))
                                .group_by(KnowledgeGraphEdge.predicate).order_by(func.count(KnowledgeGraphEdge.id).desc()).all())
            entities = {i for (i,) in session.query(KnowledgeGraphEdge.subject_id).all()} | {i for (i,) in session.query(KnowledgeGraphEdge.object_id).all()}
            return {"overview": {"relations": total, "entities": len(entities), "by_predicate": by_predicate}, "terms": [], "relations": [],
                    "total_relations": total}
        clauses = []
        for t in terms:
            like = "%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            clauses += [KnowledgeGraphEdge.subject_name.ilike(like, escape="\\"), KnowledgeGraphEdge.object_name.ilike(like, escape="\\")]
        rows = session.query(KnowledgeGraphEdge).filter(or_(*clauses)).order_by(KnowledgeGraphEdge.confidence.desc(), KnowledgeGraphEdge.subject_name).limit(limit).all()
        return {"terms": terms, "total_relations": total,
                "relations": [{"subject": r.subject_name, "predicate": r.predicate, "object": r.object_name, "confidence": r.confidence} for r in rows]}


global_knowledge_graph = KnowledgeGraphManager()
