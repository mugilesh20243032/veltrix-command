"""Read-only endpoints that report the real state of the running stack (no hardcoded claims)."""
from fastapi import APIRouter, Depends
from sqlmodel import Session

from backend.app.api.routes import get_session
from backend.app.services.runtime_report import build_memory_stats, build_runtime_report

insights_router = APIRouter(prefix="/insights", tags=["Insights"])


@insights_router.get("/runtime")
def runtime_report(session: Session = Depends(get_session)):
    """Configured and loaded voice/LLM/vector/database components, as they are right now."""
    return build_runtime_report(session)


@insights_router.get("/memory")
def memory_stats(session: Session = Depends(get_session)):
    """Memory-vault statistics: stored vs. vector-indexed memories, recent writes, vector-store health."""
    return build_memory_stats(session)
