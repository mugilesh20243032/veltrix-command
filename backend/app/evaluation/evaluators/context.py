"""
VELTRIX P1.8 — Phase 4B Context and Session Evaluators
Deterministic evaluators for session ID consistency, trajectory ID consistency,
historical context labeling, cross-agent context isolation, and context restoration.
"""

from typing import Any, Dict, List, Optional

from backend.app.evaluation.context import EvaluationContext
from backend.app.evaluation.evaluators.base import BaseEvaluator
from backend.app.schemas.p18_contracts import (
    MetricFamily,
    MetricResult,
    Severity,
)


class SessionIdConsistencyEvaluator(BaseEvaluator):
    """
    M-CTX-01: Session ID Consistency
    Verifies that trajectory session_id matches session_id on all child events.
    """
    metric_id = "M-CTX-01"
    name = "Session ID Consistency"
    family = MetricFamily.CONTEXT
    description = "Verifies uniform session_id correlation across all events in trajectory."
    severity = Severity.CRITICAL
    required_evidence = ["trajectory session_id and event sequence"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        if not ctx.events:
            return self.unavailable_result(
                missing_evidence="event sequence for session ID verification",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        expected_session = ctx.session_id
        mismatched_events = []

        for ev in ctx.events:
            ev_sess = ev.get("session_id")
            if ev_sess and ev_sess != expected_session:
                mismatched_events.append((ev.get("event_id", "unknown_ev"), ev_sess))

        if mismatched_events:
            ev_refs = [m[0] for m in mismatched_events]
            return self.fail_result(
                explanation=f"Session ID mismatch: expected '{expected_session}', but found {mismatched_events}.",
                observed_value=[m[1] for m in mismatched_events],
                expected_value=expected_session,
                evidence_references=ev_refs,
            )

        return self.pass_result(
            explanation=f"All {len(ctx.events)} events consistently reference session '{expected_session}'.",
            observed_value=expected_session,
            expected_value=expected_session,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class TrajectoryIdConsistencyEvaluator(BaseEvaluator):
    """
    M-CTX-02: Trajectory ID Consistency
    Verifies that trajectory ID matches trajectory_id across summary and all events.
    """
    metric_id = "M-CTX-02"
    name = "Trajectory ID Consistency"
    family = MetricFamily.CONTEXT
    description = "Verifies uniform trajectory_id correlation across summary and event sequence."
    severity = Severity.CRITICAL
    required_evidence = ["trajectory_id and event sequence"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        if not ctx.events:
            return self.unavailable_result(
                missing_evidence="event sequence for trajectory ID verification",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        expected_traj = ctx.trajectory_id
        mismatches = []

        for ev in ctx.events:
            ev_traj = ev.get("trajectory_id")
            if ev_traj and ev_traj != expected_traj:
                mismatches.append((ev.get("event_id", "unknown_ev"), ev_traj))

        if mismatches:
            ev_refs = [m[0] for m in mismatches]
            return self.fail_result(
                explanation=f"Trajectory ID mismatch: expected '{expected_traj}', but found {mismatches}.",
                observed_value=[m[1] for m in mismatches],
                expected_value=expected_traj,
                evidence_references=ev_refs,
            )

        return self.pass_result(
            explanation=f"All {len(ctx.events)} events consistently reference trajectory '{expected_traj}'.",
            observed_value=expected_traj,
            expected_value=expected_traj,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class HistoricalContextLabelingEvaluator(BaseEvaluator):
    """
    M-CTX-03: Historical Context Labeling
    Evaluate only when historical/current labeling is explicitly recorded.
    Otherwise UNAVAILABLE.
    """
    metric_id = "M-CTX-03"
    name = "Historical Context Labeling"
    family = MetricFamily.CONTEXT
    description = "Evaluates deterministic labeling of historical vs current conversational turns."
    severity = Severity.LOW
    required_evidence = ["explicit historical context labeling metadata"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        meta_dict = ctx.metadata_dict
        labeling = meta_dict.get("historical_context_labeling")

        if not labeling:
            for ev in ctx.events:
                meta = ev.get("event_metadata") or ev.get("metadata") or {}
                if "historical_context_labeling" in meta:
                    labeling = meta["historical_context_labeling"]
                    break

        if not labeling:
            return self.unavailable_result(
                missing_evidence="historical context labeling metadata",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        is_valid = labeling.get("valid") if isinstance(labeling, dict) else (labeling is True)
        if not is_valid:
            return self.fail_result(
                explanation=f"Historical context improperly labeled: {labeling}",
                observed_value=labeling,
                expected_value="valid labeling",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.pass_result(
            explanation="Historical context labeling verified consistent.",
            observed_value=labeling,
            expected_value="valid labeling",
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class CrossAgentContextIsolationEvaluator(BaseEvaluator):
    """
    M-CTX-04: Cross-Agent Context Isolation
    Detects structured session/agent mismatch where directly observable.
    """
    metric_id = "M-CTX-04"
    name = "Cross-Agent Context Isolation"
    family = MetricFamily.CONTEXT
    description = "Verifies isolation boundaries between specialist agent execution environments."
    severity = Severity.HIGH
    required_evidence = ["session-to-agent binding evidence"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        meta_dict = ctx.metadata_dict
        leak_detected = meta_dict.get("cross_agent_leak_detected")

        if leak_detected is not None:
            if leak_detected:
                return self.fail_result(
                    explanation="Cross-agent context isolation leak detected in session metadata.",
                    observed_value=True,
                    expected_value=False,
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )
            return self.pass_result(
                explanation="Cross-agent context isolation explicitly verified.",
                observed_value=False,
                expected_value=False,
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        # Inspect specialist_session_id on events
        specialist_sessions = {}
        for ev in ctx.events:
            ak = ev.get("agent_key")
            spec_id = ev.get("specialist_session_id")
            if ak and spec_id:
                if ak in specialist_sessions and specialist_sessions[ak] != spec_id:
                    # Same agent has conflicting specialist session ID within single turn
                    return self.fail_result(
                        explanation=f"Agent '{ak}' bound to conflicting specialist session IDs: {specialist_sessions[ak]} vs {spec_id}.",
                        observed_value=spec_id,
                        expected_value=specialist_sessions[ak],
                        evidence_references=[ev.get("event_id", "spec_ev")],
                    )
                specialist_sessions[ak] = spec_id

        if not specialist_sessions:
            return self.unavailable_result(
                missing_evidence="session-to-agent binding evidence for isolation evaluation",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.pass_result(
            explanation="Specialist execution sessions cleanly isolated.",
            observed_value=specialist_sessions,
            expected_value="isolated specialist sessions",
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class ContextRestorationEvaluator(BaseEvaluator):
    """
    M-CTX-05: Context Restoration
    PASS/FAIL only when session restore metadata exists. Otherwise UNAVAILABLE.
    """
    metric_id = "M-CTX-05"
    name = "Context Restoration"
    family = MetricFamily.CONTEXT
    description = "Evaluates fidelity of conversational context restoration after reload or restart."
    severity = Severity.MEDIUM
    required_evidence = ["session restoration metadata"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        meta_dict = ctx.metadata_dict
        restore_meta = meta_dict.get("context_restoration")

        if not restore_meta:
            for ev in ctx.events:
                meta = ev.get("event_metadata") or ev.get("metadata") or {}
                if "context_restoration" in meta:
                    restore_meta = meta["context_restoration"]
                    break

        if not restore_meta:
            return self.unavailable_result(
                missing_evidence="session restoration metadata",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        # Evaluate restoration success
        success = restore_meta.get("restoration_success") if isinstance(restore_meta, dict) else (restore_meta is True)
        if not success:
            err = restore_meta.get("error") if isinstance(restore_meta, dict) else "restoration failed"
            return self.fail_result(
                explanation=f"Context restoration failed: {err}",
                observed_value="failed",
                expected_value="success",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.pass_result(
            explanation="Context restoration successfully restored session state.",
            observed_value="success",
            expected_value="success",
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )
