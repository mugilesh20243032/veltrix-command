"""
VELTRIX P1.8 — G-R03: Freshness Requirement Check
Enforces telemetry freshness for intents that explicitly require current/live hardware state.
"""

from datetime import datetime, timezone
from typing import Optional

from backend.app.guards.context import GuardContext
from backend.app.schemas.p18_contracts import (
    GuardCheckId,
    GuardCheckResult,
    GuardRepairAction,
    GuardStatus,
    Severity,
)


def is_live_telemetry_required(ctx: GuardContext) -> bool:
    """Determine whether the turn intent or query explicitly demands live/fresh telemetry."""
    live_intents = {"CURRENT_GPU_VRAM", "GPU_STATUS", "HARDWARE_STATUS", "VRAM_USAGE"}
    if ctx.intent and ctx.intent.upper() in live_intents:
        return True

    text_to_check = f"{ctx.raw_input or ''} {ctx.normalized_input or ''}".lower()
    live_keywords = ["right now", "currently", "live", "current", "at the moment", "how much vram is my gpu using now"]
    if any(kw in text_to_check for kw in live_keywords):
        # Exclude explicit historical recall requests
        historical_keywords = ["remind me", "what did you find earlier", "what was the number", "previous result"]
        if any(h in text_to_check for h in historical_keywords):
            return False
        return True

    return False


def check_freshness(ctx: GuardContext) -> GuardCheckResult:
    """
    Evaluates G-R03.
    Verifies that tool telemetry is sufficiently fresh when the request demands live state.
    """
    if not is_live_telemetry_required(ctx):
        return GuardCheckResult(
            check_id=GuardCheckId.G_R03,
            status=GuardStatus.PASS,
            severity=Severity.INFO,
            details={"reason": "Turn does not require live state freshness."},
        )

    # If live telemetry is required, inspect tool timestamp
    now = ctx.current_timestamp or datetime.now(timezone.utc)
    threshold = ctx.freshness_threshold_seconds

    # If no tool was executed at all for a live query
    if not ctx.tool_outputs and not ctx.tool_timestamps:
        return GuardCheckResult(
            check_id=GuardCheckId.G_R03,
            status=GuardStatus.REPAIR,
            severity=Severity.HIGH,
            evidence="Live hardware telemetry required, but no diagnostic tool execution exists in context.",
            action=GuardRepairAction.REFRESH_TOOL_DATA,
            details={"threshold_seconds": threshold, "has_telemetry": False},
        )

    # Only the tools that ran for THIS answer can be stale. The session also remembers tools from earlier turns (an event-log call
    # two minutes ago, say); judging those made the guard block a correct, freshly measured reply as "unable to verify".
    this_turn = set(ctx.tool_outputs or {})
    timestamps = {k: v for k, v in ctx.tool_timestamps.items() if k in this_turn} if this_turn else ctx.tool_timestamps

    # Check timestamps for relevant tools
    for tool_name, t_stamp in timestamps.items():
        if t_stamp.tzinfo is None:
            t_stamp = t_stamp.replace(tzinfo=timezone.utc)

        age_seconds = (now - t_stamp).total_seconds()
        if age_seconds > threshold:
            return GuardCheckResult(
                check_id=GuardCheckId.G_R03,
                status=GuardStatus.REPAIR,
                severity=Severity.HIGH,
                evidence=f"Tool telemetry for '{tool_name}' is {age_seconds:.1f}s old (exceeds freshness limit of {threshold:.1f}s).",
                action=GuardRepairAction.REFRESH_TOOL_DATA,
                details={
                    "tool_name": tool_name,
                    "age_seconds": age_seconds,
                    "threshold_seconds": threshold,
                },
            )

    return GuardCheckResult(
        check_id=GuardCheckId.G_R03,
        status=GuardStatus.PASS,
        severity=Severity.INFO,
        details={"freshness_verified": True, "threshold_seconds": threshold},
    )
