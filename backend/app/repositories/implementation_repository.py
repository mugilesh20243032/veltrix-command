"""
VELTRIX P1.8 — Phase 7C Implementation Task Repository
Durable, state-locked persistence operations for implementation tasks and audit records.
PostgreSQL remains authoritative.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set
import uuid
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.app.models.entities_p18 import (
    ImplementationAuditEventRecord,
    ImplementationTaskRecord,
)
from backend.app.schemas.p18_contracts import ImplementationState, utc_now


ACTIVE_STATES: Set[str] = {
    ImplementationState.QUEUED.value,
    ImplementationState.PRECHECKING.value,
    ImplementationState.DRY_RUN.value,
    ImplementationState.APPROVED_FOR_EXECUTION.value,
    ImplementationState.EXECUTING.value,
    ImplementationState.DIFF_VALIDATING.value,
    ImplementationState.VALIDATING.value,
    ImplementationState.ROLLBACK_REQUIRED.value,
}

TERMINAL_STATES: Set[str] = {
    ImplementationState.VALIDATED.value,
    ImplementationState.BLOCKED.value,
    ImplementationState.EXECUTION_FAILED.value,
    ImplementationState.SCOPE_VIOLATION.value,
    ImplementationState.VALIDATION_FAILED.value,
    ImplementationState.ROLLED_BACK.value,
    ImplementationState.ROLLBACK_FAILED.value,
}


class ImplementationRepository:
    """Repository managing Phase 7C ImplementationTask and ImplementationAuditEvent persistence."""

    def __init__(self, session: Session):
        self.session = session

    # --------------------------------------------------------------------------
    # 1. IMPLEMENTATION TASKS
    # --------------------------------------------------------------------------

    def create_task(self, task: ImplementationTaskRecord) -> ImplementationTaskRecord:
        """Persists a new implementation task."""
        self.session.add(task)
        self.session.flush()
        return task

    def get_task(self, implementation_id: str, for_update: bool = False) -> Optional[ImplementationTaskRecord]:
        """Fetches an implementation task, optionally with row-level locking."""
        stmt = select(ImplementationTaskRecord).where(
            ImplementationTaskRecord.implementation_id == implementation_id
        )
        if for_update:
            stmt = stmt.with_for_update()
        return self.session.execute(stmt).scalar_one_or_none()

    def list_tasks(
        self,
        proposal_id: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[ImplementationTaskRecord]:
        """Lists implementation tasks with optional filters."""
        stmt = select(ImplementationTaskRecord)
        if proposal_id:
            stmt = stmt.where(ImplementationTaskRecord.proposal_id == proposal_id)
        if status:
            stmt = stmt.where(ImplementationTaskRecord.status == status)
        stmt = stmt.order_by(desc(ImplementationTaskRecord.created_at)).limit(limit).offset(offset)
        return list(self.session.execute(stmt).scalars().all())

    def get_active_task_for_proposal(self, proposal_id: str) -> Optional[ImplementationTaskRecord]:
        """Returns the current active implementation task for a proposal if one exists."""
        stmt = (
            select(ImplementationTaskRecord)
            .where(
                ImplementationTaskRecord.proposal_id == proposal_id,
                ImplementationTaskRecord.status.in_(ACTIVE_STATES),
            )
            .order_by(desc(ImplementationTaskRecord.created_at))
            .limit(1)
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def has_active_scope_conflict(
        self,
        target_scope: List[str],
        exclude_implementation_id: Optional[str] = None,
    ) -> bool:
        """
        Checks if any currently active implementation task shares overlapping scope.
        Disjoint scopes are allowed; overlapping scopes are strictly serialized.
        """
        requested_scope_set = set(target_scope)
        stmt = select(ImplementationTaskRecord).where(
            ImplementationTaskRecord.status.in_(ACTIVE_STATES)
        )
        if exclude_implementation_id:
            stmt = stmt.where(
                ImplementationTaskRecord.implementation_id != exclude_implementation_id
            )

        active_tasks = self.session.execute(stmt).scalars().all()
        for active in active_tasks:
            active_scope_list = active.target_scope if isinstance(active.target_scope, list) else []
            active_scope_set = set(active_scope_list)
            if not requested_scope_set.isdisjoint(active_scope_set):
                return True
        return False

    def transition_status(
        self,
        implementation_id: str,
        new_status: str,
        actor_id: str,
        actor_role: str,
        action: str,
        event_type: str,
        details: Optional[Dict[str, Any]] = None,
        source_revision: Optional[str] = None,
        diff_hash: Optional[str] = None,
        actual_diff: Optional[str] = None,
        validation_outcome: Optional[str] = None,
        rollback_outcome: Optional[str] = None,
        validation_results: Optional[List[Dict[str, Any]]] = None,
        rollback_state: Optional[Dict[str, Any]] = None,
        error_info: Optional[Dict[str, Any]] = None,
        workspace: Optional[str] = None,
    ) -> ImplementationTaskRecord:
        """
        Atomically updates implementation status, applies mutations, and records audit trail.
        """
        task = self.get_task(implementation_id, for_update=True)
        if not task:
            raise ValueError(f"ImplementationTask '{implementation_id}' not found.")

        previous_status = task.status
        task.status = new_status
        task.updated_at = utc_now()

        if source_revision is not None:
            task.source_revision = source_revision
        if diff_hash is not None:
            task.actual_diff_hash = diff_hash
        if actual_diff is not None:
            task.actual_diff = actual_diff
        if validation_results is not None:
            task.validation_results = validation_results
        if rollback_state is not None:
            task.rollback_state = rollback_state
        if error_info is not None:
            task.error_info = error_info
        if workspace is not None:
            task.workspace = workspace

        now = utc_now()
        if new_status == ImplementationState.EXECUTING.value and task.started_at is None:
            task.started_at = now
        elif new_status in TERMINAL_STATES and task.completed_at is None:
            task.completed_at = now

        # Append audit event
        audit = ImplementationAuditEventRecord(
            audit_id=str(uuid.uuid4()),
            implementation_id=task.implementation_id,
            proposal_id=task.proposal_id,
            proposal_version=task.proposal_version,
            event_type=event_type,
            actor_id=actor_id,
            actor_role=actor_role,
            action=action,
            previous_state=previous_status,
            new_state=new_status,
            source_revision=source_revision or task.source_revision,
            diff_hash=diff_hash or task.actual_diff_hash,
            validation_outcome=validation_outcome,
            rollback_outcome=rollback_outcome,
            details=details or {},
            created_at=now,
        )
        self.session.add(audit)
        self.session.flush()
        return task

    # --------------------------------------------------------------------------
    # 2. AUDIT TRAIL
    # --------------------------------------------------------------------------

    def get_audit_events(self, implementation_id: str) -> List[ImplementationAuditEventRecord]:
        stmt = (
            select(ImplementationAuditEventRecord)
            .where(ImplementationAuditEventRecord.implementation_id == implementation_id)
            .order_by(ImplementationAuditEventRecord.created_at)
        )
        return list(self.session.execute(stmt).scalars().all())
