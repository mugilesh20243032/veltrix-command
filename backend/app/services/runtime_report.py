"""Real values for the dashboards: what is actually configured, loaded and reachable right now.

Everything here is read from live objects (settings, engine state, the vector store, the database), so
the UI never has to hardcode claims about the stack.
"""
import logging
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from sqlalchemy import func, text
from sqlmodel import Session, select

from backend.app.config import settings
from backend.app.models.entities import PLATFORM_OWNER, AgentMemory, KnowledgeItem

logger = logging.getLogger(__name__)


def _host(url: str) -> str:
    try:
        return urlparse(url).netloc or url
    except Exception:
        return url


def build_runtime_report(session: Session) -> Dict[str, Any]:
    from backend.app.memory.embeddings import embedding_status
    from backend.app.memory.manager import global_memory_manager
    from backend.app.services.llm_provider import global_llm_provider
    from backend.app.telemetry.websocket import global_telemetry_ws_manager
    from backend.app.voice.kokoro_engine import global_kokoro_engine
    from backend.app.voice.stt_service import global_stt_service
    from backend.app.voice.voice_roster import AGENT_VOICES

    tts_engine = (settings.TTS_ENGINE or "edge").lower()
    try:
        session.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:
        logger.warning("Database ping failed: %s", exc)
        db_ok = False

    return {
        "stt": {
            "model": getattr(global_stt_service, "model_name", settings.STT_MODEL),
            "device": getattr(global_stt_service, "device", settings.STT_DEVICE),
            "compute_type": getattr(global_stt_service, "compute_type", settings.STT_COMPUTE_TYPE),
            "loaded": getattr(global_stt_service, "_model", None) is not None,
        },
        "tts": {
            "engine": tts_engine,
            "model": "Kokoro-82M" if tts_engine == "kokoro" else None,
            "device": global_kokoro_engine.device if tts_engine == "kokoro" else None,
            "loaded": global_kokoro_engine._model is not None if tts_engine == "kokoro" else False,
            "voices": len(AGENT_VOICES) if tts_engine == "kokoro" else 0,
        },
        "llm": {
            "provider": settings.LLM_PROVIDER,
            "model": getattr(global_llm_provider, "model", settings.LLM_MODEL),
            "host": _host(getattr(global_llm_provider, "base_url", settings.LLM_BASE_URL)),
            "fallback_count": getattr(global_llm_provider, "fallback_count", 0),
            "last_completion_source": getattr(global_llm_provider, "last_completion_source", "none"),
        },
        "vector": {**global_memory_manager.status(), "embeddings": embedding_status()},
        "database": {"dialect": session.get_bind().dialect.name, "reachable": db_ok},
        "telemetry": {"ws_clients": len(global_telemetry_ws_manager.active_connections)},
    }


def build_memory_stats(session: Session, user_id: Optional[str] = None) -> Dict[str, Any]:
    from backend.app.memory.embeddings import embedding_status
    from backend.app.memory.manager import global_memory_manager

    mine = [AgentMemory.user_id == user_id] if user_id is not None else []
    total = session.exec(select(func.count()).select_from(AgentMemory).where(*mine)).one()
    vector = {**global_memory_manager.status(), "embeddings": embedding_status(), "metric": "cosine"}
    # A vector_id column value proves nothing (old rows point into an abandoned collection of random vectors),
    # so when the store is reachable "indexed" is what it actually holds, capped by the number of memories.
    if vector["reachable"] and vector["points"] is not None:
        if user_id in (None, "local"):          # one owner: the whole index is theirs
            indexed = min(vector["points"], total)
        else:
            # The index is shared, so count this user's memories that it really holds.
            client = global_memory_manager._get_client()
            if client is None:
                indexed = min(vector["points"], total)
            else:
                owned = set(session.exec(select(AgentMemory.id).where(*mine)).all())
                indexed = len(owned & global_memory_manager._indexed_memory_ids(client))
    else:
        indexed = session.exec(
            select(func.count()).select_from(AgentMemory).where(AgentMemory.vector_id.is_not(None), *mine)
        ).one()
    visible = [KnowledgeItem.user_id.in_({user_id, PLATFORM_OWNER})] if user_id is not None else []
    knowledge = session.exec(select(func.count()).select_from(KnowledgeItem).where(*visible)).one()
    recent = session.exec(select(AgentMemory).where(*mine).order_by(AgentMemory.created_at.desc()).limit(5)).all()
    return {
        "total": total,
        "indexed": indexed,
        "index_percent": round(100.0 * indexed / total, 1) if total else 0.0,
        "knowledge_items": knowledge,
        "recent": [
            {
                "agent_key": m.agent_key,
                "type": m.memory_type,
                "indexed": m.vector_id is not None,
                "snippet": (m.content or "")[:70],
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in recent
        ],
        "vector": vector,
    }
