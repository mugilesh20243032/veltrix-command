"""
VELTRIX P1.8 — G-R04: Agent Identity Check
Compares active agent key against explicit self-identification claims in the candidate response.
"""

import re
from backend.app.guards.context import GuardContext
from backend.app.schemas.p18_contracts import (
    GuardCheckId,
    GuardCheckResult,
    GuardRepairAction,
    GuardStatus,
    Severity,
)

KNOWN_AGENT_NAMES = {
    "maya": "Maya",
    "byte": "Byte",
    "warren": "Warren",
    "aria": "Aria",
    "shield": "Shield",
    "tara": "Tara",
    "forge": "Felix",
    "atlas": "Atlas",
    "pulse": "Parker",
}


def check_agent_identity(ctx: GuardContext) -> GuardCheckResult:
    """
    Evaluates G-R04.
    Ensures that a specialist agent does not misidentify itself as Maya or another agent.
    """
    if not ctx.final_response_candidate or not ctx.active_agent_key:
        return GuardCheckResult(
            check_id=GuardCheckId.G_R04,
            status=GuardStatus.PASS,
            severity=Severity.INFO,
            details={"reason": "No response text or active agent key to evaluate."},
        )

    active_key = ctx.active_agent_key.lower()
    active_name = KNOWN_AGENT_NAMES.get(active_key, active_key.capitalize())
    candidate = ctx.final_response_candidate

    # Search for self-identification patterns: "I'm [Name]", "I am [Name]", "I am still [Name]", "This is [Name]", "[Name] here"
    id_pattern = re.compile(
        r'\b(?:i\'?m|i\s+am(?:\s+still)?|this\s+is)\s+([A-Za-z]+)\b|\b([A-Za-z]+)\s+here\b',
        flags=re.IGNORECASE
    )

    matches = id_pattern.findall(candidate)
    claimed_identities = set()
    for m in matches:
        name = m[0] or m[1]
        if name and name.lower() in KNOWN_AGENT_NAMES:
            claimed_identities.add(name.lower())

    # If the response explicitly claims an identity other than the active agent
    conflicting_identities = [id_name for id_name in claimed_identities if id_name != active_key]

    if conflicting_identities:
        conflicting_display = [KNOWN_AGENT_NAMES.get(k, k.capitalize()) for k in conflicting_identities]
        return GuardCheckResult(
            check_id=GuardCheckId.G_R04,
            status=GuardStatus.REPAIR,
            severity=Severity.HIGH,
            evidence=f"Active agent is '{active_name}', but candidate response self-identified as '{', '.join(conflicting_display)}'.",
            action=GuardRepairAction.REGENERATE_WITH_IDENTITY,
            details={
                "active_agent": active_key,
                "claimed_identities": conflicting_identities,
            },
        )

    return GuardCheckResult(
        check_id=GuardCheckId.G_R04,
        status=GuardStatus.PASS,
        severity=Severity.INFO,
        details={"active_agent": active_key, "identity_valid": True},
    )
