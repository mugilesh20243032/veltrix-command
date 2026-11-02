"""
VELTRIX P1.8 — Phase 6A Structured Failure Fingerprinting
Deterministic, canonical fingerprinting derived exclusively from structured failure evidence.
Independent of process hash randomization.
"""

import hashlib
import json
from typing import Any, Dict, Optional, Tuple


FINGERPRINT_VERSION = "fp-v1"

# Metrics where agent identity is an intrinsic, pattern-defining discriminator
AGENT_DEFINING_FAMILIES = {"identity", "agent"}
AGENT_DEFINING_METRICS = {
    "M-IDN-01", "M-IDN-02", "M-IDN-03",
    "M-AGT-01", "M-AGT-02", "M-AGT-03", "M-AGT-04",
}


def canonicalize_value(val: Any) -> Any:
    """Recursively canonicalizes primitive values for deterministic serialization."""
    if val is None:
        return None
    if isinstance(val, str):
        return val.strip().lower()
    if isinstance(val, (int, float, bool)):
        return val
    if isinstance(val, (list, tuple, set)):
        return sorted([canonicalize_value(item) for item in val if item is not None], key=lambda x: str(x))
    if isinstance(val, dict):
        return {
            str(k).strip().lower(): canonicalize_value(v)
            for k, v in sorted(val.items())
            if v is not None
        }
    return str(val).strip().lower()


def build_failure_fingerprint(
    metric_id: str,
    metric_family: str,
    evaluator_version: str = "deterministic-v1",
    failure_class: Optional[str] = None,
    agent_key: Optional[str] = None,
    tool_name: Optional[str] = None,
    guard_check_id: Optional[str] = None,
    failure_code: Optional[str] = None,
    evidence_category: Optional[str] = None,
    extra_discriminators: Optional[Dict[str, Any]] = None,
    version: str = FINGERPRINT_VERSION,
) -> Tuple[str, str, Dict[str, Any]]:
    """
    Constructs a deterministic canonical fingerprint for an evaluation failure.

    Returns:
        (fingerprint_str, version_str, canonical_payload_dict)
    """
    clean_metric_id = metric_id.strip().upper() if metric_id else "UNKNOWN_METRIC"
    clean_family = metric_family.strip().lower() if metric_family else "unknown_family"
    clean_eval_version = evaluator_version.strip().lower() if evaluator_version else "deterministic-v1"
    
    # Derive failure_class if not explicitly provided
    if not failure_class:
        failure_class = f"{clean_family.upper()}_FAILURE"
    clean_failure_class = failure_class.strip().upper()

    # Determine whether agent_key is a pattern-defining discriminator
    effective_agent = None
    if clean_metric_id in AGENT_DEFINING_METRICS or clean_family in AGENT_DEFINING_FAMILIES:
        effective_agent = agent_key.strip().lower() if agent_key else None
    elif clean_family == "tool" and agent_key:
        # Tool failures by specific agent can differentiate agent-tool incompatibilities
        effective_agent = agent_key.strip().lower()
    elif agent_key:
        effective_agent = agent_key.strip().lower()

    # Canonical components dictionary
    canonical_components: Dict[str, Any] = {
        "version": version,
        "metric_id": clean_metric_id,
        "metric_family": clean_family,
        "evaluator_version": clean_eval_version,
        "failure_class": clean_failure_class,
    }

    if effective_agent is not None:
        canonical_components["agent_key"] = effective_agent
    if tool_name:
        canonical_components["tool_name"] = tool_name.strip().lower()
    if guard_check_id:
        canonical_components["guard_check_id"] = guard_check_id.strip().lower()
    if failure_code:
        canonical_components["failure_code"] = failure_code.strip().upper()
    if evidence_category:
        canonical_components["evidence_category"] = evidence_category.strip().lower()

    if extra_discriminators:
        canonical_extra = canonicalize_value(extra_discriminators)
        if canonical_extra:
            canonical_components["extra"] = canonical_extra

    # Canonical JSON encoding: sorted keys, compact separators, UTF-8
    canonical_json = json.dumps(canonical_components, sort_keys=True, separators=(",", ":"))
    sha256_hash = hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()
    
    fingerprint = f"{version}_{sha256_hash}"
    return fingerprint, version, canonical_components
