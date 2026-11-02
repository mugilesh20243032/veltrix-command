"""
VELTRIX P1.8 — Phase 7C Controlled Implementation & Validation API
Authoritative REST control endpoints for implementation tasks, dry runs, execution, validation, and rollback.
ALL ENDPOINTS ENFORCE TRUSTED IDENTITY AUTHORIZATION.
NO ARBITRARY CODE OR SHELL EXECUTION IS EVER EXPOSED.
"""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.governance.identity import (
    TrustedServicePrincipal,
    get_trusted_principal,
    require_implementation_authority,
)
from backend.app.implementation.engine import (
    ImplementationEngine,
    global_implementation_engine,
)
from backend.app.implementation.exceptions import (
    ApprovalBindingError,
    ConcurrencyConflictError,
    DiffVerificationError,
    ExecutionFailureError,
    ImplementationError,
    PreconditionFailureError,
    ResourceLimitExceededError,
    RollbackRequiredError,
    ScopeViolationError,
    UnsupportedChangeTypeError,
    ValidationFailureError,
)
from backend.app.models.entities_p18 import ImplementationTaskRecord
from backend.app.repositories.implementation_repository import ImplementationRepository
from backend.app.schemas.p18_contracts import (
    ImplementationPlan,
    ReviewerRole,
)


implementations_router = APIRouter(prefix="", tags=["intelligence", "implementations"])


def get_db():
    from backend.app.main import get_db_session
    db = get_db_session()
    try:
        yield db
    finally:
        db.close()


def _format_task(task: ImplementationTaskRecord) -> Dict[str, Any]:
    return {
        "implementation_id": task.implementation_id,
        "proposal_id": task.proposal_id,
        "proposal_version": task.proposal_version,
        "status": task.status,
        "change_type": task.change_type,
        "target_scope": task.target_scope,
        "approved_review_ids": task.approved_review_ids,
        "source_revision": task.source_revision,
        "workspace": task.workspace,
        "actual_diff_hash": task.actual_diff_hash,
        "actual_diff": task.actual_diff,
        "validation_results": task.validation_results or [],
        "rollback_state": task.rollback_state,
        "error_info": task.error_info,
        "metadata": task.task_metadata or {},
        "started_at": task.started_at.isoformat() if task.started_at else None,
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "updated_at": task.updated_at.isoformat() if task.updated_at else None,
    }


class CreateImplementationRequest(BaseModel):
    proposal_version: int = Field(default=1, description="Exact proposal version to bind and implement")
    plan: Optional[ImplementationPlan] = Field(default=None, description="Optional custom typed implementation plan")


class RollbackRequest(BaseModel):
    reason: str = Field(default="Manual rollback requested", description="Reason for rollback execution")


# ------------------------------------------------------------------------------
# 1. READ ENDPOINTS
# ------------------------------------------------------------------------------

@implementations_router.get("/implementations")
def list_implementations(
    proposal_id: Optional[str] = Query(None, description="Filter by proposal ID"),
    status: Optional[str] = Query(None, description="Filter by implementation status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    principal: TrustedServicePrincipal = Depends(get_trusted_principal),
):
    """Lists implementation tasks with optional filters."""
    repo = ImplementationRepository(db)
    tasks = repo.list_tasks(proposal_id=proposal_id, status=status, limit=limit, offset=offset)
    return {
        "count": len(tasks),
        "limit": limit,
        "offset": offset,
        "items": [_format_task(t) for t in tasks],
    }


@implementations_router.get("/implementations/{implementation_id}")
def get_implementation(
    implementation_id: str,
    db: Session = Depends(get_db),
    principal: TrustedServicePrincipal = Depends(get_trusted_principal),
):
    """Retrieves specific implementation details and audit event history."""
    repo = ImplementationRepository(db)
    task = repo.get_task(implementation_id)
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Implementation task '{implementation_id}' not found.",
        )
    audits = repo.get_audit_events(implementation_id)
    formatted_audits = [
        {
            "audit_id": a.audit_id,
            "event_type": a.event_type,
            "actor_id": a.actor_id,
            "actor_role": a.actor_role,
            "action": a.action,
            "previous_state": a.previous_state,
            "new_state": a.new_state,
            "source_revision": a.source_revision,
            "diff_hash": a.diff_hash,
            "validation_outcome": a.validation_outcome,
            "rollback_outcome": a.rollback_outcome,
            "details": a.details,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in audits
    ]
    formatted = _format_task(task)
    formatted["audit_events"] = formatted_audits
    return formatted


@implementations_router.get("/proposals/{proposal_id}/implementations")
def list_proposal_implementations(
    proposal_id: str,
    db: Session = Depends(get_db),
    principal: TrustedServicePrincipal = Depends(get_trusted_principal),
):
    """Lists all implementation tasks associated with a proposal."""
    repo = ImplementationRepository(db)
    tasks = repo.list_tasks(proposal_id=proposal_id)
    return {
        "proposal_id": proposal_id,
        "count": len(tasks),
        "items": [_format_task(t) for t in tasks],
    }


# ------------------------------------------------------------------------------
# 2. MUTATION / CONTROL ENDPOINTS
# ------------------------------------------------------------------------------

@implementations_router.post("/proposals/{proposal_id}/implement", status_code=status.HTTP_201_CREATED)
def create_implementation_task(
    proposal_id: str,
    payload: Optional[CreateImplementationRequest] = None,
    db: Session = Depends(get_db),
    principal: TrustedServicePrincipal = Depends(require_implementation_authority),
):
    """Creates a bound implementation task for an APPROVED proposal."""
    version = payload.proposal_version if payload else 1
    custom_plan = payload.plan if payload else None

    try:
        task = global_implementation_engine.create_task(
            session=db,
            proposal_id=proposal_id,
            proposal_version=version,
            principal=principal,
            custom_plan=custom_plan,
        )
        db.commit()
        return _format_task(task)
    except (ApprovalBindingError, UnsupportedChangeTypeError) as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except ConcurrencyConflictError as cce:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(cce))
    except ImplementationError as ie:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(ie))
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Internal error: {exc}")


@implementations_router.post("/implementations/{implementation_id}/dry-run")
def dry_run_implementation(
    implementation_id: str,
    db: Session = Depends(get_db),
    principal: TrustedServicePrincipal = Depends(require_implementation_authority),
):
    """Runs dry run simulation; calculates proposed diff and plan hash without mutating files."""
    try:
        result = global_implementation_engine.run_dry_run(
            session=db,
            implementation_id=implementation_id,
            principal=principal,
        )
        db.commit()
        return result
    except PreconditionFailureError as pfe:
        db.commit()  # commit blocked state update
        raise HTTPException(status_code=status.HTTP_412_PRECONDITION_FAILED, detail=str(pfe))
    except (ApprovalBindingError, ScopeViolationError) as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Dry run error: {exc}")


@implementations_router.post("/implementations/{implementation_id}/execute")
def execute_implementation_endpoint(
    implementation_id: str,
    db: Session = Depends(get_db),
    principal: TrustedServicePrincipal = Depends(require_implementation_authority),
):
    """Executes typed bounded actions in an isolated temporary workspace."""
    try:
        task = global_implementation_engine.execute_implementation(
            session=db,
            implementation_id=implementation_id,
            principal=principal,
        )
        db.commit()
        return _format_task(task)
    except ScopeViolationError as sve:
        db.commit()  # commit scope violation state
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(sve))
    except ExecutionFailureError as efe:
        db.commit()  # commit execution failure state
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(efe))
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Execution error: {exc}")


@implementations_router.post("/implementations/{implementation_id}/validate")
def validate_implementation_endpoint(
    implementation_id: str,
    db: Session = Depends(get_db),
    principal: TrustedServicePrincipal = Depends(require_implementation_authority),
):
    """Runs validation suite and mandatory regression gates. Rolls back automatically on failure."""
    try:
        task = global_implementation_engine.run_validation(
            session=db,
            implementation_id=implementation_id,
            principal=principal,
        )
        db.commit()
        return _format_task(task)
    except ValidationFailureError as vfe:
        db.commit()  # commit validation failed and rolled back state
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(vfe))
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Validation error: {exc}")


@implementations_router.post("/implementations/{implementation_id}/rollback")
def rollback_implementation_endpoint(
    implementation_id: str,
    payload: Optional[RollbackRequest] = None,
    db: Session = Depends(get_db),
    principal: TrustedServicePrincipal = Depends(require_implementation_authority),
):
    """Executes deterministic rollback from saved pre-mutation snapshot."""
    reason = payload.reason if payload else "Manual rollback requested"
    try:
        task = global_implementation_engine.execute_rollback(
            session=db,
            implementation_id=implementation_id,
            principal=principal,
            reason=reason,
        )
        db.commit()
        return _format_task(task)
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Rollback error: {exc}")
