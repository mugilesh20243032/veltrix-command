"""
VELTRIX P1.8 — Phase 6A Failure Patterns & Failures Query API
Read-only inspection endpoints for evaluation failures and recurring failure patterns.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.models.entities_p18 import FailurePatternRecord, FailureRecordModel
from backend.app.repositories.failure_pattern_repository import FailurePatternRepository


patterns_router = APIRouter(prefix="", tags=["intelligence", "patterns"])


def get_db():
    from backend.app.main import get_db_session
    db = get_db_session()
    try:
        yield db
    finally:
        db.close()


def _format_failure(f: FailureRecordModel) -> Dict[str, Any]:
    return {
        "failure_id": f.failure_id,
        "evaluation_id": f.evaluation_id,
        "trajectory_id": f.trajectory_id,
        "session_id": f.session_id,
        "turn_id": f.turn_id,
        "metric_id": f.metric_id,
        "metric_family": f.metric_family,
        "evaluator_version": f.evaluator_version,
        "agent_key": f.agent_key,
        "severity": f.severity,
        "failure_status": f.failure_status,
        "failure_class": f.failure_class,
        "fingerprint": f.fingerprint,
        "fingerprint_version": f.fingerprint_version,
        "evidence_references": f.evidence_references,
        "occurred_at": f.occurred_at.isoformat() if f.occurred_at else None,
        "created_at": f.created_at.isoformat() if f.created_at else None,
        "metadata": f.failure_metadata or {},
    }


def _format_pattern(p: FailurePatternRecord) -> Dict[str, Any]:
    return {
        "pattern_id": p.pattern_id,
        "pattern_version": p.pattern_version,
        "status": p.status,
        "fingerprint": p.fingerprint,
        "metric_family": p.metric_family,
        "metric_ids": p.metric_ids or [],
        "agent_keys": p.agent_keys or [],
        "occurrence_count": p.occurrence_count,
        "distinct_trajectory_count": p.distinct_trajectory_count,
        "distinct_session_count": p.distinct_session_count,
        "first_seen_at": p.first_seen_at.isoformat() if p.first_seen_at else None,
        "last_seen_at": p.last_seen_at.isoformat() if p.last_seen_at else None,
        "confidence": p.confidence,
        "severity": p.severity,
        "evidence_summary": p.evidence_summary or {},
        "representative_failure_ids": p.representative_failure_ids or [],
        "metadata": p.pattern_metadata or {},
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }


@patterns_router.get("/patterns")
def list_patterns(
    status: Optional[str] = Query(None, description="Filter by PatternStatus: CANDIDATE, VALIDATED, CONFIRMED"),
    metric_family: Optional[str] = Query(None, description="Filter by metric family"),
    severity: Optional[str] = Query(None, description="Filter by severity"),
    from_date: Optional[datetime] = Query(None, description="Filter records seen after this timestamp"),
    to_date: Optional[datetime] = Query(None, description="Filter records seen before this timestamp"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Lists aggregated failure patterns with filtering and pagination."""
    repo = FailurePatternRepository(db)
    records = repo.list_patterns(
        status=status,
        metric_family=metric_family,
        severity=severity,
        from_date=from_date,
        to_date=to_date,
        limit=limit,
        offset=offset,
    )
    return {
        "patterns": [_format_pattern(p) for p in records],
        "count": len(records),
        "limit": limit,
        "offset": offset,
    }


@patterns_router.get("/patterns/{pattern_id}")
def get_pattern(pattern_id: str, db: Session = Depends(get_db)):
    """Retrieves an individual failure pattern by ID."""
    repo = FailurePatternRepository(db)
    pattern = repo.get_pattern(pattern_id)
    if not pattern:
        raise HTTPException(status_code=404, detail=f"Pattern {pattern_id} not found")
    return _format_pattern(pattern)


@patterns_router.get("/patterns/{pattern_id}/failures")
def get_pattern_failures(pattern_id: str, db: Session = Depends(get_db)):
    """Retrieves all concrete failure instances linked to a pattern."""
    repo = FailurePatternRepository(db)
    pattern = repo.get_pattern(pattern_id)
    if not pattern:
        raise HTTPException(status_code=404, detail=f"Pattern {pattern_id} not found")
    failures = repo.get_pattern_failures(pattern_id)
    return {
        "pattern_id": pattern_id,
        "failures": [_format_failure(f) for f in failures],
        "count": len(failures),
    }


@patterns_router.get("/failures")
def list_failures(
    metric_id: Optional[str] = Query(None),
    metric_family: Optional[str] = Query(None),
    agent_key: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    trajectory_id: Optional[str] = Query(None),
    session_id: Optional[str] = Query(None),
    fingerprint: Optional[str] = Query(None),
    from_date: Optional[datetime] = Query(None),
    to_date: Optional[datetime] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """Lists individual failure records with filtering and pagination."""
    repo = FailurePatternRepository(db)
    records = repo.list_failure_records(
        metric_id=metric_id,
        metric_family=metric_family,
        agent_key=agent_key,
        severity=severity,
        trajectory_id=trajectory_id,
        session_id=session_id,
        fingerprint=fingerprint,
        from_date=from_date,
        to_date=to_date,
        limit=limit,
        offset=offset,
    )
    return {
        "failures": [_format_failure(f) for f in records],
        "count": len(records),
        "limit": limit,
        "offset": offset,
    }


@patterns_router.get("/failures/{failure_id}")
def get_failure(failure_id: str, db: Session = Depends(get_db)):
    """Retrieves an individual failure record by ID."""
    repo = FailurePatternRepository(db)
    failure = repo.get_failure_record(failure_id)
    if not failure:
        raise HTTPException(status_code=404, detail=f"Failure record {failure_id} not found")
    return _format_failure(failure)
