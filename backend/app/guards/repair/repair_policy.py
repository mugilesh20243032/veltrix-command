"""
VELTRIX P1.8 — Runtime Guard Repair Policy & Fallback Construction
Provides deterministic repair action mapping, repair execution, and evidence-only fallback synthesis.
"""

import logging
from typing import Any, Callable, Dict, Optional, Tuple

from backend.app.guards.context import GuardContext
from backend.app.schemas.p18_contracts import (
    GuardCheckId,
    GuardRepairAction,
    GuardStatus,
)

logger = logging.getLogger("veltrix.guard.repair")

# Deterministic mapping from failed check to repair action
CHECK_TO_REPAIR_ACTION: Dict[GuardCheckId, GuardRepairAction] = {
    GuardCheckId.G_R01: GuardRepairAction.REGENERATE_GROUNDED_RESPONSE,
    GuardCheckId.G_R02: GuardRepairAction.REGENERATE_GROUNDED_RESPONSE,
    GuardCheckId.G_R03: GuardRepairAction.REFRESH_TOOL_DATA,
    GuardCheckId.G_R04: GuardRepairAction.REGENERATE_WITH_IDENTITY,
    GuardCheckId.G_R05: GuardRepairAction.EXECUTE_REQUIRED_TOOL,
    GuardCheckId.G_R06: GuardRepairAction.REGENERATE_GROUNDED_RESPONSE,
}


def build_evidence_fallback(ctx: GuardContext) -> Optional[str]:
    """
    Constructs a deterministic, evidence-only fallback string directly from tool outputs.
    No speculative or hallucinations are allowed. If evidence is insufficient, returns None.
    """
    if not ctx.tool_outputs:
        return None

    active_key = ctx.active_agent_key.lower()

    # Hardware/Byte specific evidence synthesis
    for tool_name, data in ctx.tool_outputs.items():
        if not isinstance(data, dict):
            continue

        v_status = data.get("vram_status") if isinstance(data.get("vram_status"), dict) else data

        # Check for VRAM data
        used_gb = v_status.get("used_gb") or v_status.get("vram_used_gb")
        total_gb = v_status.get("total_gb") or v_status.get("vram_total_gb")
        util_pct = v_status.get("utilization_pct") or v_status.get("gpu_utilization_pct")
        cuda_avail = data.get("cuda_available")

        parts = []
        if used_gb is not None and total_gb is not None:
            pct_str = f" ({util_pct}%)" if util_pct is not None else ""
            parts.append(f"VRAM usage is currently {used_gb} GB out of {total_gb} GB{pct_str}.")

        if cuda_avail is not None:
            status_str = "available" if cuda_avail else "unavailable"
            parts.append(f"CUDA is {status_str} on this system.")

        if parts:
            prefix = "Byte here. " if active_key == "byte" else ""
            return prefix + " ".join(parts)

    return None
