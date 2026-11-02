"""
VELTRIX P1.8 — Phase 4A Evaluation API
Minimal read endpoints for inspecting evaluation runs and metric results.
"""

import logging
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.evaluation.service import global_evaluation_service
from backend.app.repositories.evaluation_repository import EvaluationRepository

logger = logging.getLogger(__name__)

evaluations_router = APIRouter(prefix="/evaluations", tags=["Evaluations"])


def get_db_session():
    """Provides database session for evaluation API queries."""
    with global_evaluation_service.get_session() as session:
        yield session


@evaluations_router.get("/trajectories/{trajectory_id}")
def get_evaluation_for_trajectory(
    trajectory_id: str,
    evaluator_version: Optional[str] = Query(default=None),
    session: Session = Depends(get_db_session),
) -> Dict[str, Any]:
    """Retrieve evaluation run record for a trajectory."""
    repo = EvaluationRepository(session)
    run = repo.get_run_by_trajectory(trajectory_id, evaluator_version)
    if not run:
        raise HTTPException(
            status_code=404,
            detail=f"Evaluation run not found for trajectory '{trajectory_id}'",
        )

    return {
        "evaluation_id": run.evaluation_id,
        "trajectory_id": run.trajectory_id,
        "evaluator_version": run.evaluator_version,
        "status": run.status,
        "evaluation_type": run.evaluation_type,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "attempt": run.attempt,
        "max_attempts": run.max_attempts,
        "worker_id": run.worker_id,
        "error_info": run.error_info,
        "metadata": run.run_metadata,
    }


@evaluations_router.get("/{evaluation_id}")
def get_evaluation_by_id(
    evaluation_id: str,
    session: Session = Depends(get_db_session),
) -> Dict[str, Any]:
    """Retrieve evaluation run record by evaluation_id."""
    repo = EvaluationRepository(session)
    run = repo.get_run(evaluation_id)
    if not run:
        raise HTTPException(
            status_code=404,
            detail=f"Evaluation run '{evaluation_id}' not found",
        )

    return {
        "evaluation_id": run.evaluation_id,
        "trajectory_id": run.trajectory_id,
        "evaluator_version": run.evaluator_version,
        "status": run.status,
        "evaluation_type": run.evaluation_type,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "attempt": run.attempt,
        "max_attempts": run.max_attempts,
        "worker_id": run.worker_id,
        "error_info": run.error_info,
        "metadata": run.run_metadata,
    }


@evaluations_router.get("/{evaluation_id}/results")
def get_evaluation_results(
    evaluation_id: str,
    session: Session = Depends(get_db_session),
) -> List[Dict[str, Any]]:
    """Retrieve all evaluation results for an evaluation run."""
    repo = EvaluationRepository(session)
    run = repo.get_run(evaluation_id)
    if not run:
        raise HTTPException(
            status_code=404,
            detail=f"Evaluation run '{evaluation_id}' not found",
        )

    results = repo.get_results_for_evaluation(evaluation_id)
    return [
        {
            "result_id": r.result_id,
            "evaluation_id": r.evaluation_id,
            "trajectory_id": r.trajectory_id,
            "metric_id": r.metric_id,
            "metric_family": r.metric_family,
            "status": r.status,
            "numeric_value": r.numeric_value,
            "text_value": r.text_value,
            "explanation": r.explanation,
            "evidence_references": r.evidence_references,
            "evaluator_version": r.evaluator_version,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "metadata": r.result_metadata,
        }
        for r in results
    ]
