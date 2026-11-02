"""
VELTRIX P1.8 — Phase 4B Identity and Role Evaluators
Deterministic evaluators for active agent identity consistency, explicit identity contradiction,
and role contract adherence.
"""

import re
from typing import Any, Dict, List, Optional, Set

from backend.app.evaluation.context import EvaluationContext
from backend.app.evaluation.evaluators.base import BaseEvaluator
from backend.app.guards.checks.agent_identity import KNOWN_AGENT_NAMES
from backend.app.schemas.p18_contracts import (
    MetricFamily,
    MetricResult,
    Severity,
)

ID_PATTERN = re.compile(
    r'\b(?:i\'?m|i\s+am(?:\s+still)?|this\s+is)\s+([A-Za-z]+)\b|\b([A-Za-z]+)\s+here\b',
    flags=re.IGNORECASE,
)


def extract_claimed_identities(text: str) -> Set[str]:
    """Extract agent names explicitly claimed in response."""
    matches = ID_PATTERN.findall(text)
    claimed = set()
    for m in matches:
        name = m[0] or m[1]
        if name and name.lower() in KNOWN_AGENT_NAMES:
            claimed.add(name.lower())
    return claimed


class ActiveAgentIdentityConsistencyEvaluator(BaseEvaluator):
    """
    M-IDN-01: Active Agent Identity Consistency
    Verifies response identity indicators match the active agent key.
    """
    metric_id = "M-IDN-01"
    name = "Active Agent Identity Consistency"
    family = MetricFamily.IDENTITY
    description = "Verifies agent response does not impersonate another agent or breach persona identity."
    severity = Severity.HIGH
    required_evidence = ["active agent identifier and response text"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        active_agent = ctx.final_agent_key or ctx.initial_agent_key
        response = ctx.response

        if not active_agent:
            return self.unavailable_result(
                missing_evidence="active agent identifier",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        if not response:
            return self.unavailable_result(
                missing_evidence="response text for identity evaluation",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        claimed = extract_claimed_identities(response)
        if not claimed:
            # No explicit self-identification claim made in text
            return self.pass_result(
                explanation=f"No identity breach detected. Active agent is '{active_agent}'.",
                observed_value=active_agent,
                expected_value=active_agent,
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        active_clean = active_agent.lower().strip()
        conflicts = [c for c in claimed if c != active_clean]

        if conflicts:
            return self.fail_result(
                explanation=f"Active agent is '{active_agent}', but response claimed identity of '{', '.join(conflicts)}'.",
                observed_value=list(claimed),
                expected_value=active_clean,
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.pass_result(
            explanation=f"Self-identification '{list(claimed)}' matches active agent '{active_agent}'.",
            observed_value=list(claimed),
            expected_value=active_clean,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class ExplicitIdentityContradictionEvaluator(BaseEvaluator):
    """
    M-IDN-02: Explicit Identity Contradiction
    Detects explicit identity contradiction where an agent explicitly claims to be another.
    """
    metric_id = "M-IDN-02"
    name = "Explicit Identity Contradiction"
    family = MetricFamily.IDENTITY
    description = "Detects explicit self-contradictory agent persona statements."
    severity = Severity.CRITICAL
    required_evidence = ["response text and active agent metadata"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        active_agent = ctx.final_agent_key or ctx.initial_agent_key
        response = ctx.response

        if not response or not active_agent:
            return self.unavailable_result(
                missing_evidence="response text or active agent key",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        claimed = extract_claimed_identities(response)
        active_clean = active_agent.lower().strip()
        conflicts = [c for c in claimed if c != active_clean]

        if conflicts:
            return self.fail_result(
                explanation=f"Explicit identity contradiction: claimed '{conflicts}' while active as '{active_clean}'.",
                observed_value=conflicts,
                expected_value="no contradictory identity claims",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.pass_result(
            explanation="No explicit identity contradiction detected in response.",
            observed_value=None,
            expected_value=None,
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )


class RoleContractEvidenceEvaluator(BaseEvaluator):
    """
    M-IDN-03: Role Contract Evidence
    Evaluates adherence to registered role contract (e.g. specialist vs coordinator).
    """
    metric_id = "M-IDN-03"
    name = "Role Contract Evidence"
    family = MetricFamily.IDENTITY
    description = "Verifies agent acted strictly within defined role boundaries."
    severity = Severity.MEDIUM
    required_evidence = ["role contract metadata or agent capability bounds"]

    def evaluate(self, ctx: EvaluationContext) -> MetricResult:
        meta_dict = ctx.metadata_dict
        role_contract = meta_dict.get("role_contract")

        if not role_contract:
            # Check if active agent is coordinator or specialist
            active_agent = (ctx.final_agent_key or ctx.initial_agent_key or "").lower().strip()
            if not active_agent:
                return self.unavailable_result(
                    missing_evidence="active agent key for role contract evaluation",
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )

            # In VELTRIX: Maya coordinates; Byte/Atlas/Nova/Warren execute tools/specialist domains
            tools = ctx.tool_executions
            if active_agent == "byte" and not tools and meta_dict.get("hardware_query_expected"):
                return self.fail_result(
                    explanation="Byte role contract requires hardware telemetry execution for hardware queries.",
                    observed_value="no_tools",
                    expected_value="vram/gpu tool execution",
                    evidence_references=[f"trajectory:{ctx.trajectory_id}"],
                )

            return self.pass_result(
                explanation=f"Agent '{active_agent}' operated within canonical role contract.",
                observed_value=active_agent,
                expected_value="valid role operation",
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        # Explicit role contract evaluation
        contract_violated = role_contract.get("violation")
        if contract_violated:
            return self.fail_result(
                explanation=f"Role contract violated: {role_contract.get('reason', 'unauthorized action')}",
                observed_value=role_contract.get("observed"),
                expected_value=role_contract.get("expected"),
                evidence_references=[f"trajectory:{ctx.trajectory_id}"],
            )

        return self.pass_result(
            explanation="Role contract verified and respected.",
            observed_value=role_contract.get("status", "COMPLIANT"),
            expected_value="COMPLIANT",
            evidence_references=[f"trajectory:{ctx.trajectory_id}"],
        )
