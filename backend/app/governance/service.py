"""
VELTRIX P1.8 — Phase 7B Proposal Governance & Review Council Service
Implements the human-governance authorization layer for improvement proposals.
Enforces reviewer role authorization, version locking, risk gates, consensus models,
and immutable append-only review audit trails.

APPROVAL IS STRICTLY AN AUTHORIZATION DECISION.
APPROVAL IS NOT DEPLOYMENT, NOT CODE EXECUTION, NOT CONFIGURATION MUTATION.
"""

from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid
from loguru import logger
from sqlalchemy.orm import Session

from backend.app.governance.identity import GovernanceIdentity
from backend.app.models.entities_p18 import (
    GovernanceAuditEventRecord,
    ImprovementProposalRecord,
    ProposalReviewRecord,
)
from backend.app.repositories.governance_repository import GovernanceRepository
from backend.app.repositories.proposal_repository import ProposalRepository
from backend.app.schemas.p18_contracts import (
    ChangeType,
    P18EventEnvelope,
    P18EventType,
    ProposalStatus,
    ReviewDecision,
    ReviewerRole,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class GovernanceAuthorizationError(Exception):
    """Raised when an actor lacks authority for a governance operation."""
    pass


class StaleProposalVersionError(Exception):
    """Raised when a review targets an outdated proposal version."""
    pass


class MissingAcknowledgementsError(Exception):
    """Raised when required governance acknowledgement fields are omitted."""
    pass


class ConflictOfInterestError(Exception):
    """Raised when a proposal creator attempts self-approval."""
    pass


class ProposalGovernanceService:
    """Authoritative service coordinating proposal governance and Review Council workflows."""

    def __init__(
        self,
        event_sink: Optional[Callable[[P18EventEnvelope], Any]] = None,
    ):
        self._event_sink = event_sink

    def _dispatch_event(
        self,
        event_type: P18EventType,
        payload: Dict[str, Any],
        trajectory_id: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> None:
        """Dispatches canonical P18EventEnvelope for governance lifecycle events."""
        effective_traj = trajectory_id or "traj_governance"
        effective_sess = session_id or (f"sess_{effective_traj}" if effective_traj else "sess_governance")

        envelope = P18EventEnvelope(
            event_id=str(uuid.uuid4()),
            event_type=event_type,
            schema_version=1,
            timestamp=utc_now(),
            session_id=effective_sess,
            trajectory_id=effective_traj,
            sequence=0,
            agent_key="governance_council",
            source="governance_service",
            payload=payload,
        )

        if self._event_sink:
            try:
                self._event_sink(envelope)
            except Exception as e:
                logger.warning(f"Error dispatching governance event to custom sink: {e}")
        else:
            try:
                from backend.app.persistence.service import global_trajectory_persistence
                global_trajectory_persistence.schedule_persist_event(envelope)
            except Exception as e:
                logger.debug(f"Direct outbox dispatch for governance event skipped: {e}")

    def submit_review(
        self,
        session: Session,
        proposal_id: str,
        proposal_version: int,
        identity: GovernanceIdentity,
        decision: ReviewDecision,
        decision_reason: str,
        evidence_acknowledged: bool = False,
        validation_plan_acknowledged: bool = False,
        rollback_plan_acknowledged: bool = False,
        risk_assessment: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        review_metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Submits an append-only proposal review and computes consensus/state machine transitions.
        """
        prop_repo = ProposalRepository(session)
        gov_repo = GovernanceRepository(session)

        # 1. Check idempotency
        if idempotency_key:
            existing = gov_repo.get_review_by_idempotency_key(idempotency_key)
            if existing:
                prop = prop_repo.get_proposal(proposal_id)
                return {
                    "status": "EXISTING",
                    "review_id": existing.review_id,
                    "proposal_id": proposal_id,
                    "proposal_version": existing.proposal_version,
                    "proposal_status": prop.status if prop else "UNKNOWN",
                    "decision": existing.decision,
                    "review": existing,
                }

        # 2. Fetch proposal with row lock for concurrency safety
        prop = prop_repo.get_proposal(proposal_id)
        if not prop:
            raise ValueError(f"Proposal '{proposal_id}' not found")

        # 3. Version Lock Check: Target version must match active version exactly
        if prop.proposal_version != proposal_version:
            gov_repo.record_audit_event(
                GovernanceAuditEventRecord(
                    proposal_id=proposal_id,
                    proposal_version=proposal_version,
                    event_type=P18EventType.GOVERNANCE_STALE_VERSION_REJECTED.value,
                    actor_id=identity.reviewer_id,
                    actor_role=identity.reviewer_role.value,
                    action="REVIEW_REJECTED_STALE_VERSION",
                    reason=f"Target version {proposal_version} does not match active version {prop.proposal_version}",
                    created_at=utc_now(),
                )
            )
            session.flush()
            raise StaleProposalVersionError(
                f"Proposal version mismatch: target version is {proposal_version}, but active proposal version is {prop.proposal_version}."
            )

        # 4. Role Authorization Check
        if identity.is_read_only():
            gov_repo.record_audit_event(
                GovernanceAuditEventRecord(
                    proposal_id=proposal_id,
                    proposal_version=proposal_version,
                    event_type=P18EventType.GOVERNANCE_AUTHORIZATION_DENIED.value,
                    actor_id=identity.reviewer_id,
                    actor_role=identity.reviewer_role.value,
                    action="READ_ONLY_REVIEW_ATTEMPT",
                    reason="VIEWER role is read-only and cannot submit review decisions",
                    created_at=utc_now(),
                )
            )
            session.flush()
            raise GovernanceAuthorizationError(f"Role '{identity.reviewer_role.value}' is read-only.")

        if decision in (ReviewDecision.APPROVE, ReviewDecision.REJECT):
            if not identity.can_approve_or_reject():
                gov_repo.record_audit_event(
                    GovernanceAuditEventRecord(
                        proposal_id=proposal_id,
                        proposal_version=proposal_version,
                        event_type=P18EventType.GOVERNANCE_AUTHORIZATION_DENIED.value,
                        actor_id=identity.reviewer_id,
                        actor_role=identity.reviewer_role.value,
                        action="UNAUTHORIZED_DECISION_ATTEMPT",
                        reason=f"Role '{identity.reviewer_role.value}' lacks authority for decision '{decision.value}'",
                        created_at=utc_now(),
                    )
                )
                session.flush()
                raise GovernanceAuthorizationError(
                    f"Role '{identity.reviewer_role.value}' cannot {decision.value} proposals. Only REVIEWER and ADMIN are authorized."
                )

        # 5. Reason Validation for REJECT and DEFER
        if decision in (ReviewDecision.REJECT, ReviewDecision.DEFER):
            if not decision_reason or not decision_reason.strip():
                raise ValueError(f"Decision '{decision.value}' requires a non-empty decision reason.")

        # 6. Specific Approval Gates
        if decision == ReviewDecision.APPROVE:
            # 6a. Conflict of interest: creator cannot approve their own proposal
            creator_id = (prop.proposal_metadata or {}).get("created_by")
            if creator_id and identity.reviewer_id == creator_id:
                gov_repo.record_audit_event(
                    GovernanceAuditEventRecord(
                        proposal_id=proposal_id,
                        proposal_version=proposal_version,
                        event_type=P18EventType.GOVERNANCE_AUTHORIZATION_DENIED.value,
                        actor_id=identity.reviewer_id,
                        actor_role=identity.reviewer_role.value,
                        action="SELF_APPROVAL_ATTEMPT",
                        reason="Proposal creator cannot serve as independent approver",
                        created_at=utc_now(),
                    )
                )
                session.flush()
                raise ConflictOfInterestError("Proposal creator cannot approve their own proposal.")

            # 6b. Maturity / Blocked Checks
            if (prop.proposal_metadata or {}).get("pattern_status") == "CANDIDATE":
                raise GovernanceAuthorizationError("Cannot approve proposal derived from CANDIDATE pattern.")
            if (prop.proposal_metadata or {}).get("blocked_by_unknowns"):
                raise GovernanceAuthorizationError("Cannot approve proposal with unresolved critical unknowns.")

            # 6c. Required Acknowledgements
            if not (evidence_acknowledged and validation_plan_acknowledged and rollback_plan_acknowledged):
                missing = []
                if not evidence_acknowledged:
                    missing.append("evidence")
                if not validation_plan_acknowledged:
                    missing.append("validation_plan")
                if not rollback_plan_acknowledged:
                    missing.append("rollback_plan")
                gov_repo.record_audit_event(
                    GovernanceAuditEventRecord(
                        proposal_id=proposal_id,
                        proposal_version=proposal_version,
                        event_type=P18EventType.GOVERNANCE_AUTHORIZATION_DENIED.value,
                        actor_id=identity.reviewer_id,
                        actor_role=identity.reviewer_role.value,
                        action="MISSING_ACKNOWLEDGEMENTS",
                        reason=f"Missing required acknowledgements: {', '.join(missing)}",
                        created_at=utc_now(),
                    )
                )
                session.flush()
                raise MissingAcknowledgementsError(
                    f"Approval requires explicit acknowledgment of: {', '.join(missing)}"
                )

            # 6d. Change-Type Gate Validations
            self._validate_change_type_gates(prop)

        # 7. Record the Immutable Review Entry
        review_record = ProposalReviewRecord(
            review_id=f"rev_{uuid.uuid4().hex[:12]}",
            proposal_id=proposal_id,
            proposal_version=proposal_version,
            reviewer_id=identity.reviewer_id,
            reviewer_role=identity.reviewer_role.value,
            decision=decision.value,
            decision_reason=decision_reason,
            risk_assessment=risk_assessment or (prop.risk.get("risk_level") if isinstance(prop.risk, dict) else "MEDIUM"),
            evidence_acknowledged=evidence_acknowledged,
            validation_plan_acknowledged=validation_plan_acknowledged,
            rollback_plan_acknowledged=rollback_plan_acknowledged,
            idempotency_key=idempotency_key,
            review_metadata=review_metadata or {},
            created_at=utc_now(),
        )
        saved_review = gov_repo.save_review(review_record)

        # 8. Compute Lifecycle State Transition
        prior_status = prop.status
        new_status, consensus_met = self._calculate_next_status(
            session=session,
            prop=prop,
            identity=identity,
            decision=decision,
        )

        if new_status != prior_status:
            prop.status = new_status
            session.flush()

        # 9. Record Governance Audit Event
        audit_event = GovernanceAuditEventRecord(
            proposal_id=proposal_id,
            proposal_version=proposal_version,
            event_type=f"proposal.{decision.value.lower()}",
            actor_id=identity.reviewer_id,
            actor_role=identity.reviewer_role.value,
            action=f"SUBMIT_{decision.value}",
            decision=decision.value,
            reason=decision_reason,
            before_state={"status": prior_status},
            after_state={"status": new_status, "consensus_met": consensus_met},
            created_at=utc_now(),
        )
        gov_repo.record_audit_event(audit_event)

        # 10. Dispatch Canonical P18 Event
        if decision == ReviewDecision.APPROVE:
            if consensus_met:
                self._dispatch_event(
                    event_type=P18EventType.PROPOSAL_APPROVED,
                    payload={
                        "proposal_id": proposal_id,
                        "proposal_version": proposal_version,
                        "status": new_status,
                        "reviewer_id": identity.reviewer_id,
                        "reviewer_role": identity.reviewer_role.value,
                    },
                )
            else:
                self._dispatch_event(
                    event_type=P18EventType.GOVERNANCE_INSUFFICIENT_APPROVALS,
                    payload={
                        "proposal_id": proposal_id,
                        "proposal_version": proposal_version,
                        "status": new_status,
                        "reviewer_id": identity.reviewer_id,
                        "required_reviews": self._get_required_approvals_count(prop),
                    },
                )
        elif decision == ReviewDecision.REJECT:
            self._dispatch_event(
                event_type=P18EventType.PROPOSAL_REJECTED,
                payload={
                    "proposal_id": proposal_id,
                    "proposal_version": proposal_version,
                    "status": new_status,
                    "reviewer_id": identity.reviewer_id,
                    "reason": decision_reason,
                },
            )
        elif decision == ReviewDecision.DEFER:
            self._dispatch_event(
                event_type=P18EventType.PROPOSAL_DEFERRED,
                payload={
                    "proposal_id": proposal_id,
                    "proposal_version": proposal_version,
                    "status": new_status,
                    "reviewer_id": identity.reviewer_id,
                    "reason": decision_reason,
                },
            )

        # 11. Optional Langfuse projection
        try:
            self._project_governance_to_langfuse(prop, saved_review, new_status)
        except Exception as e:
            logger.debug(f"Langfuse governance projection failed safely: {e}")

        return {
            "status": "RECORDED",
            "review_id": saved_review.review_id,
            "proposal_id": proposal_id,
            "proposal_version": proposal_version,
            "decision": decision.value,
            "proposal_status": new_status,
            "consensus_met": consensus_met,
            "review": saved_review,
        }

    def _validate_change_type_gates(self, prop: ImprovementProposalRecord) -> None:
        """Enforces change-type specific governance validation requirements."""
        ct = prop.change_type
        val_plan = prop.validation_plan if isinstance(prop.validation_plan, dict) else {}
        rb_plan = prop.rollback_plan if isinstance(prop.rollback_plan, dict) else {}

        if ct == ChangeType.CONFIGURATION.value:
            if not rb_plan.get("procedure"):
                raise MissingAcknowledgementsError("CONFIGURATION proposals require non-empty rollback procedure.")

        elif ct == ChangeType.PROMPT_RULE.value:
            if not val_plan.get("regression_criteria"):
                raise MissingAcknowledgementsError("PROMPT_RULE proposals require regression replay criteria.")

        elif ct == ChangeType.TOOL_BEHAVIOR.value:
            if not val_plan.get("required_tests"):
                raise MissingAcknowledgementsError("TOOL_BEHAVIOR proposals require dedicated tool test suite.")

        elif ct == ChangeType.GUARD_RULE.value:
            if not val_plan.get("regression_criteria"):
                raise MissingAcknowledgementsError("GUARD_RULE proposals require Runtime Guard regression suite.")

        elif ct == ChangeType.ROUTING_RULE.value:
            if not val_plan.get("required_tests"):
                raise MissingAcknowledgementsError("ROUTING_RULE proposals require routing regression tests.")

        elif ct == ChangeType.CODE.value:
            reg = val_plan.get("regression_criteria", {})
            if "108/108" not in str(reg.get("p17c_baseline", "")):
                raise MissingAcknowledgementsError("CODE proposals require full P1.7C baseline preservation criteria.")

    def _get_required_approvals_count(self, prop: ImprovementProposalRecord) -> int:
        risk_data = prop.risk if isinstance(prop.risk, dict) else {}
        risk_level = str(risk_data.get("risk_level", "LOW")).upper()
        if risk_level in ("HIGH", "CRITICAL"):
            return 2
        return 1

    def _calculate_next_status(
        self,
        session: Session,
        prop: ImprovementProposalRecord,
        identity: GovernanceIdentity,
        decision: ReviewDecision,
    ) -> Tuple[str, bool]:
        """Calculates state machine transition and multi-reviewer consensus."""
        if decision == ReviewDecision.REJECT:
            return ProposalStatus.REJECTED.value, True

        if decision == ReviewDecision.DEFER:
            return ProposalStatus.DEFERRED.value, True

        if decision == ReviewDecision.APPROVE:
            risk_data = prop.risk if isinstance(prop.risk, dict) else {}
            risk_level = str(risk_data.get("risk_level", "LOW")).upper()

            gov_repo = GovernanceRepository(session)
            approvals = gov_repo.get_approvals_for_version(prop.proposal_id, prop.proposal_version)

            # Build distinct approvers set
            approver_roles: Dict[str, str] = {}
            for app in approvals:
                approver_roles[app.reviewer_id] = app.reviewer_role

            distinct_approvers = set(approver_roles.keys())
            has_admin = any(role == ReviewerRole.ADMIN.value for role in approver_roles.values())

            # 1. LOW / MEDIUM RISK: Single reviewer is sufficient
            if risk_level in ("LOW", "MEDIUM"):
                return ProposalStatus.APPROVED.value, True

            # 2. HIGH RISK: Minimum 2 independent reviewers
            if risk_level == "HIGH":
                if len(distinct_approvers) >= 2:
                    return ProposalStatus.APPROVED.value, True
                else:
                    return ProposalStatus.PENDING_REVIEW.value, False

            # 3. CRITICAL RISK: Minimum 2 independent reviewers including at least one ADMIN
            if risk_level == "CRITICAL":
                if len(distinct_approvers) >= 2 and has_admin:
                    return ProposalStatus.APPROVED.value, True
                else:
                    return ProposalStatus.PENDING_REVIEW.value, False

        return prop.status, False

    def _project_governance_to_langfuse(
        self,
        proposal: ImprovementProposalRecord,
        review: ProposalReviewRecord,
        new_status: str,
    ) -> None:
        """Non-blocking, failure-isolated Langfuse observability projection."""
        try:
            from backend.app.observability import is_langfuse_enabled, global_tracer
            if is_langfuse_enabled() and global_tracer and getattr(global_tracer, "is_enabled", False):
                sanitized_meta = {
                    "proposal_id": proposal.proposal_id,
                    "proposal_version": proposal.proposal_version,
                    "review_id": review.review_id,
                    "reviewer_id": review.reviewer_id,
                    "decision": review.decision,
                    "new_status": new_status,
                }
                logger.debug(f"Langfuse projection for governance review '{review.review_id}': {sanitized_meta}")
        except Exception as e:
            logger.debug(f"Langfuse governance projection skipped: {e}")


global_governance_service = ProposalGovernanceService()
