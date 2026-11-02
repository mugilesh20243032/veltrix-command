"""
VELTRIX P1.8 — Phase 6B Reflection Query API
Read-only inspection endpoints for analytical reflections on recurring failure patterns.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.models.entities_p18 import ReflectionRecord
from backend.app.repositories.failure_pattern_repository import FailurePatternRepository
from backend.app.repositories.reflection_repository import ReflectionRepository


reflections_router = APIRouter(prefix="", tags=["intelligence", "reflections"])


def get_db():
    from backend.app.main import get_db_session
    db = get_db_session()
    try:
        yield db
    finally:
        db.close()


def _format_reflection(r: ReflectionRecord) -> Dict[str, Any]:
    return {
        "reflection_id": r.reflection_id,
        "pattern_id": r.pattern_id,
        "reflection_version": r.reflection_version,
        "status": r.status,
        "generated_at": r.generated_at.isoformat() if r.generated_at else None,
        "pattern_status": r.pattern_status,
        "observation_summary": r.observation_summary or {},
        "evidence": r.evidence or [],
        "counterevidence": r.counterevidence or [],
        "hypotheses": r.hypotheses or [],
        "unknowns": r.unknowns or [],
        "confidence": r.confidence,
        "actionability": r.actionability,
        "supporting_failure_ids": r.supporting_failure_ids or [],
        "supporting_trajectory_ids": r.supporting_trajectory_ids or [],
        "evaluator_versions": r.evaluator_versions or [],
        "metadata": r.reflection_metadata or {},
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


@reflections_router.get("/reflections")
def list_reflections(
    pattern_id: Optional[str] = Query(None, description="Filter by pattern ID"),
    status: Optional[str] = Query(None, description="Filter by ReflectionStatus: CREATED, REVIEWED, SUPERSEDED"),
    actionability: Optional[str] = Query(None, description="Filter by Actionability: LOW, MEDIUM, HIGH"),
    reflection_version: Optional[str] = Query(None, description="Filter by version, e.g. reflection-v1"),
    min_confidence: Optional[float] = Query(None, ge=0.0, le=1.0, description="Minimum confidence filter"),
    max_confidence: Optional[float] = Query(None, ge=0.0, le=1.0, description="Maximum confidence filter"),
    from_date: Optional[datetime] = Query(None, description="Filter generated after timestamp"),
    to_date: Optional[datetime] = Query(None, description="Filter generated before timestamp"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Lists reflection records with filtering and pagination."""
    repo = ReflectionRepository(db)
    records = repo.list_reflections(
        pattern_id=pattern_id,
        status=status,
        actionability=actionability,
        reflection_version=reflection_version,
        min_confidence=min_confidence,
        max_confidence=max_confidence,
        from_date=from_date,
        to_date=to_date,
        limit=limit,
        offset=offset,
    )
    return {
        "reflections": [_format_reflection(r) for r in records],
        "count": len(records),
        "limit": limit,
        "offset": offset,
    }


@reflections_router.get("/reflections/{reflection_id}")
def get_reflection(reflection_id: str, db: Session = Depends(get_db)):
    """Retrieves a specific reflection record by ID."""
    repo = ReflectionRepository(db)
    refl = repo.get_reflection(reflection_id)
    if not refl:
        raise HTTPException(status_code=404, detail=f"Reflection '{reflection_id}' not found")
    return _format_reflection(refl)


@reflections_router.get("/patterns/{pattern_id}/reflections")
def get_pattern_reflections(pattern_id: str, db: Session = Depends(get_db)):
    """Retrieves all reflections associated with a specific pattern."""
    pat_repo = FailurePatternRepository(db)
    if not pat_repo.get_pattern(pattern_id):
        raise HTTPException(status_code=404, detail=f"Pattern '{pattern_id}' not found")

    repo = ReflectionRepository(db)
    records = repo.get_reflections_for_pattern(pattern_id)
    return {
        "pattern_id": pattern_id,
        "reflections": [_format_reflection(r) for r in records],
        "count": len(records),
    }
