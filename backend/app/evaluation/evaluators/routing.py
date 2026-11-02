"""
VELTRIX P1.8 — Phase 4B Routing Evaluators
Deterministic evaluators for routing decision, agent validity, activation consistency,
handoff sequences, return-to-Maya, and agent stickiness.
"""

from typing import List, Set

from backend.app.evaluation.context import EvaluationContext
from backend.app.evaluation.evaluators.base import BaseEvaluator
from backend.app.schemas.p18_contracts import (
    MetricFamily,
    MetricResult,
    P18EventType,
    Severity,
)

# Canonical VELTRIX registered agents
REGISTERED_AGENTS: Set[str] = {
    "maya",
    "byte",
    "atlas",
    "nova",
    "generalist",
    "specialist",
}


class RoutingDecisionPresentEvaluator(BaseEvaluator):
    """
    M-ROU-01: Routing Decision Present
    PASS if routing.decided event exists or routing agent recorded in trajectory.
    UNAVAILABLE otherwise.
    """
    metric_id = "M-ROU-01"
    name = "Routing Decision Present"
    family = MetricFamily.ROUTING
    description = "Verifies deterministic evidence of an explicit agent routing decision."
    severity = Severity.HIGH
    required_evidence = ["routing.decided event or trajectory routing agent"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        route_events = ctx.get_events_by_type(P18EventType.ROUTING_DECIDED)
        if route_events:
            ev = route_events[0]
            agent = ev.get("agent_key") or (ev.get("event_metadata") or {}).get("target_agent")
            return self.pass_result(
                explanation=f"Explicit routing decision event recorded with target agent '{agent}'.",
                observed_value=agent,
                expected_value="routing decision event",
                evidence_references=[ev.get("event_id", "route_ev")],
            )

        if ctx.final_agent_key or ctx.initial_agent_key:
            agent = ctx.final_agent_key or ctx.initial_agent_key
            return self.pass_result(
                explanation=f"Routing agent recorded in trajectory summary: '{agent}'.",
                observed_value=agent,
                expected_value="routing decision",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.unavailable_result(
            missing_evidence="routing.decided event or trajectory routing agent",
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class SelectedAgentValidEvaluator(BaseEvaluator):
    """
    M-ROU-02: Selected Agent Valid
    Routing agent must correspond to an existing registered agent when registry evidence exists.
    """
    metric_id = "M-ROU-02"
    name = "Selected Agent Valid"
    family = MetricFamily.ROUTING
    description = "Verifies the routed agent exists in the canonical agent registry."
    severity = Severity.HIGH
    required_evidence = ["selected agent identifier"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        selected_agent = None
        ref_id = f"trajectory:{ctx.trajectory_id}"

        route_events = ctx.get_events_by_type(P18EventType.ROUTING_DECIDED)
        if route_events:
            ev = route_events[0]
            selected_agent = ev.get("agent_key") or (ev.get("event_metadata") or {}).get("target_agent")
            ref_id = ev.get("event_id", ref_id)

        if not selected_agent:
            selected_agent = ctx.final_agent_key or ctx.initial_agent_key

        if not selected_agent:
            return self.unavailable_result(
                missing_evidence="selected agent identifier",
                evidence_references=[ref_id],
            )

        clean_agent = selected_agent.lower().strip()
        if clean_agent in REGISTERED_AGENTS:
            return self.pass_result(
                explanation=f"Selected agent '{selected_agent}' is valid in canonical agent registry.",
                observed_value=selected_agent,
                expected_value=sorted(list(REGISTERED_AGENTS)),
                evidence_references=[ref_id],
            )

        return self.fail_result(
            explanation=f"Selected agent '{selected_agent}' is NOT recognized in canonical agent registry.",
            observed_value=selected_agent,
            expected_value=sorted(list(REGISTERED_AGENTS)),
            evidence_references=[ref_id],
        )


class AgentActivationConsistencyEvaluator(BaseEvaluator):
    """
    M-ROU-03: Agent Activation Consistency
    Routing decision and agent.activated event agree.
    PASS if agree, FAIL if they disagree, UNAVAILABLE if activation or routing evidence missing.
    """
    metric_id = "M-ROU-03"
    name = "Agent Activation Consistency"
    family = MetricFamily.ROUTING
    description = "Verifies the routed agent matches the activated agent."
    severity = Severity.HIGH
    required_evidence = ["routing decision and agent.activated event"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        routed_agent = None
        route_ref = None

        route_events = ctx.get_events_by_type(P18EventType.ROUTING_DECIDED)
        if route_events:
            ev = route_events[0]
            routed_agent = ev.get("agent_key") or (ev.get("event_metadata") or {}).get("target_agent")
            route_ref = ev.get("event_id")

        if not routed_agent:
            routed_agent = ctx.initial_agent_key or ctx.final_agent_key
            route_ref = f"trajectory:{ctx.trajectory_id}"

        act_events = ctx.get_events_by_type(P18EventType.AGENT_ACTIVATED)
        if not act_events:
            # Check for SESSION_ACTIVATED or activation in event types
            act_events = [e for e in ctx.events if "activated" in str(e.get("event_type", "")).lower()]

        if not routed_agent:
            return self.unavailable_result(
                missing_evidence="routing decision evidence",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        if not act_events:
            return self.unavailable_result(
                missing_evidence="agent.activated event",
                evidence_references=[route_ref] if route_ref else [],
            )

        act_ev = act_events[0]
        act_ref = act_ev.get("event_id", "act_ev")
        activated_agent = act_ev.get("agent_key") or (act_ev.get("event_metadata") or {}).get("agent_key")

        if not activated_agent:
            return self.unavailable_result(
                missing_evidence="activated agent key in activation event",
                evidence_references=[act_ref],
            )

        if routed_agent.lower().strip() == activated_agent.lower().strip():
            return self.pass_result(
                explanation=f"Routed agent '{routed_agent}' matches activated agent '{activated_agent}'.",
                observed_value=activated_agent,
                expected_value=routed_agent,
                evidence_references=[route_ref, act_ref] if route_ref else [act_ref],
            )

        return self.fail_result(
            explanation=f"Routing decision selected '{routed_agent}' but '{activated_agent}' was activated.",
            observed_value=activated_agent,
            expected_value=routed_agent,
            evidence_references=[route_ref, act_ref] if route_ref else [act_ref],
        )


class HandoffConsistencyEvaluator(BaseEvaluator):
    """
    M-ROU-04: Handoff Consistency
    handoff.created / handoff.accepted sequence is structurally valid.
    NOT_APPLICABLE if no handoffs occur.
    """
    metric_id = "M-ROU-04"
    name = "Handoff Consistency"
    family = MetricFamily.ROUTING
    description = "Verifies structural integrity and state transition of agent handoff pairs."
    severity = Severity.HIGH
    required_evidence = ["handoff.created and handoff.accepted events"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        created_events = ctx.get_events_by_type(P18EventType.HANDOFF_CREATED)
        accepted_events = ctx.get_events_by_type(P18EventType.HANDOFF_ACCEPTED)

        # Fallback to general event checks
        if not created_events:
            created_events = [e for e in ctx.events if "handoff" in str(e.get("event_type", "")).lower() and "created" in str(e.get("event_type", "")).lower()]
        if not accepted_events:
            accepted_events = [e for e in ctx.events if "handoff" in str(e.get("event_type", "")).lower() and "accepted" in str(e.get("event_type", "")).lower()]

        if not created_events and not accepted_events:
            return self.not_applicable_result(
                explanation="No agent handoffs occurred in this trajectory.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        if created_events and not accepted_events:
            ev = created_events[0]
            meta = ev.get("event_metadata") or ev.get("metadata") or {}
            # If explicit rejection is recorded, it's a known failure
            if meta.get("rejected") or meta.get("status") == "rejected":
                return self.fail_result(
                    explanation="Handoff was rejected.",
                    observed_value="rejected",
                    expected_value="accepted",
                    evidence_references=[ev.get("event_id", "handoff_cr")],
                )
            return self.fail_result(
                explanation="Handoff was created but never accepted.",
                observed_value="created_without_accepted",
                expected_value="handoff.accepted",
                evidence_references=[ev.get("event_id", "handoff_cr")],
            )

        if accepted_events and not created_events:
            ev = accepted_events[0]
            return self.fail_result(
                explanation="Handoff was accepted without preceding handoff.created event.",
                observed_value="accepted_without_created",
                expected_value="handoff.created",
                evidence_references=[ev.get("event_id", "handoff_ac")],
            )

        # Compare created vs accepted target agent
        c_ev = created_events[0]
        a_ev = accepted_events[0]
        c_meta = c_ev.get("event_metadata") or c_ev.get("metadata") or {}
        a_meta = a_ev.get("event_metadata") or a_ev.get("metadata") or {}

        target_c = c_ev.get("agent_key") or c_meta.get("target_agent")
        target_a = a_ev.get("agent_key") or a_meta.get("target_agent")

        if target_c and target_a and target_c.lower().strip() != target_a.lower().strip():
            return self.fail_result(
                explanation=f"Handoff target mismatch: created for '{target_c}' but accepted by '{target_a}'.",
                observed_value=target_a,
                expected_value=target_c,
                evidence_references=[c_ev.get("event_id", "h_cr"), a_ev.get("event_id", "h_ac")],
            )

        return self.pass_result(
            explanation="Handoff sequence is structurally consistent and validly accepted.",
            observed_value={"created": target_c, "accepted": target_a},
            expected_value="matched handoff pair",
            evidence_references=[c_ev.get("event_id", "h_cr"), a_ev.get("event_id", "h_ac")],
        )


class ReturnToMayaConsistencyEvaluator(BaseEvaluator):
    """
    M-ROU-05: Return-to-Maya Consistency
    Return event exists when expected.
    NOT_APPLICABLE when trajectory legitimately terminates with specialist handling.
    """
    metric_id = "M-ROU-05"
    name = "Return-to-Maya Consistency"
    family = MetricFamily.ROUTING
    description = "Verifies proper control return to Maya coordinator when expected."
    severity = Severity.MEDIUM
    required_evidence = ["return expectation and coordinator resumption event"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        meta_dict = ctx.metadata_dict
        return_expected = meta_dict.get("return_to_maya_expected")

        # Check events for explicit return requirement
        if return_expected is None:
            for ev in ctx.events:
                m = ev.get("event_metadata") or ev.get("metadata") or {}
                if "return_to_maya_expected" in m:
                    return_expected = m["return_to_maya_expected"]
                    break

        if return_expected is None:
            # Trajectory legitimately completed without explicit coordinator return requirement
            return self.not_applicable_result(
                explanation="No explicit return-to-Maya was required for this trajectory.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        if not return_expected:
            return self.not_applicable_result(
                explanation="Trajectory explicitly marked as not requiring return to Maya.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        # Return was expected; verify return/resumption event exists
        resumed_events = [
            e for e in ctx.events
            if e.get("event_type") in ("MAYA_RESUMED", "coordinator.resumed")
            or "resumed" in str(e.get("event_type", "")).lower()
            or (e.get("agent_key") == "maya" and e.get("event_type") == P18EventType.AGENT_ACTIVATED)
        ]

        if resumed_events:
            ev = resumed_events[0]
            return self.pass_result(
                explanation="Control was properly returned to Maya coordinator as expected.",
                observed_value="maya_resumed",
                expected_value="maya_resumed",
                evidence_references=[ev.get("event_id", "resume_ev")],
            )

        return self.fail_result(
            explanation="Return to Maya was expected but no return/resumption event was recorded.",
            observed_value="missing_return",
            expected_value="maya_resumed",
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class AgentStickinessEvaluator(BaseEvaluator):
    """
    M-ROU-06: Agent Stickiness
    Specialist remains active across turns unless explicit handoff or return occurs.
    Only evaluate when trajectory contains enough turns/events.
    NOT_APPLICABLE when no specialist stickiness expectation exists.
    UNAVAILABLE when required evidence is missing.
    FAIL only when structured evidence proves prior specialist was active and changed unexpectedly without handoff/return.
    """
    metric_id = "M-ROU-06"
    name = "Agent Stickiness"
    family = MetricFamily.ROUTING
    description = "Verifies specialist continuity across multi-turn exchanges without spurious switching."
    severity = Severity.MEDIUM
    required_evidence = ["multi-turn event sequence or stickiness metadata"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        meta_dict = ctx.metadata_dict
        stickiness_checked = meta_dict.get("agent_stickiness_checked")
        stickiness_expected = meta_dict.get("stickiness_expected")

        if stickiness_expected is False:
            return self.not_applicable_result(
                explanation="Stickiness not expected for this single-turn or stateless interaction.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        # Check explicit stickiness metadata flag if present
        if stickiness_checked is not None:
            if stickiness_checked is True:
                return self.pass_result(
                    explanation="Specialist agent stickiness maintained across conversational turns.",
                    observed_value="sticky",
                    expected_value="sticky",
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )
            else:
                return self.fail_result(
                    explanation="Agent stickiness violated: unexpected agent switch without explicit handoff.",
                    observed_value="unprompted_switch",
                    expected_value="sticky",
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )

        # Gather agent keys and events across sequence
        agent_events = [ev for ev in ctx.events if ev.get("agent_key")]

        # If only coordinator (Maya) was active or no specialist ever active
        agents_seen = [ev.get("agent_key", "").lower().strip() for ev in agent_events]
        unique_agents = set(agents_seen)

        if not agent_events or (len(unique_agents) <= 1 and "maya" in unique_agents and stickiness_expected is None):
            return self.not_applicable_result(
                explanation="No specialist stickiness requirement applies to single-agent coordinator turns.",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        if len(agent_events) < 2:
            return self.unavailable_result(
                missing_evidence="multi-turn agent execution sequence",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        # Identify transitions between consecutive agent actions
        transitions = []
        for ev in agent_events:
            ak = (ev.get("agent_key") or "").lower().strip()
            if ak and (not transitions or transitions[-1][0] != ak):
                transitions.append((ak, ev.get("event_id", "ev"), ev.get("event_type")))

        if len(transitions) <= 1:
            # Single agent stayed consistent throughout all turns
            return self.pass_result(
                explanation=f"Specialist agent '{transitions[0][0]}' remained consistently active across turns.",
                observed_value=transitions[0][0],
                expected_value=transitions[0][0],
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        # Multiple agent transitions occurred. Check if transitions are accompanied by explicit handoff or return events.
        has_handoff = ctx.has_event(P18EventType.HANDOFF_CREATED) or any("handoff" in str(e.get("event_type", "")).lower() for e in ctx.events)
        has_return = any(
            e.get("event_type") in ("MAYA_RESUMED", "coordinator.resumed")
            or "resumed" in str(e.get("event_type", "")).lower()
            or (e.get("agent_key") == "maya" and "return" in str(e.get("event_type", "")).lower())
            for e in ctx.events
        ) or meta_dict.get("return_to_maya_expected") is True or meta_dict.get("has_return_event") is True

        # Check transition details: specialist -> maya (return) or specialist -> specialist (handoff)
        prev_agent = transitions[0][0]
        for curr_agent, ev_id, ev_type in transitions[1:]:
            if curr_agent != prev_agent:
                # Switching to Maya: valid if return event or handoff exists
                if curr_agent == "maya" and (has_return or has_handoff):
                    prev_agent = curr_agent
                    continue
                # Switching to another specialist: valid if explicit handoff exists
                if has_handoff:
                    prev_agent = curr_agent
                    continue

                # Unexpected switch without handoff or return
                return self.fail_result(
                    explanation=f"Agent switched from '{prev_agent}' to '{curr_agent}' without explicit handoff or return event.",
                    observed_value={"from": prev_agent, "to": curr_agent},
                    expected_value="explicit handoff or return",
                    evidence_references=[ev_id],
                )

        return self.pass_result(
            explanation="Agent transitions validly accompanied by explicit handoff or return events.",
            observed_value=[t[0] for t in transitions],
            expected_value="valid agent transitions",
            evidence_references=[t[1] for t in transitions],
        )
