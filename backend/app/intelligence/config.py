"""
VELTRIX P1.8 — Phase 6A Intelligence Configuration
Centralized configuration parameters for failure pattern detection and lifecycle progression.
"""

from dataclasses import dataclass
import os
from typing import Optional


@dataclass(frozen=True)
class PatternDetectionConfig:
    """Immutable configuration for deterministic failure pattern detection."""
    enabled: bool
    fingerprint_version: str
    
    # Candidate creation thresholds
    min_occurrences: int
    min_trajectories: int
    
    # Validated status thresholds
    validated_min_occurrences: int
    validated_min_trajectories: int
    validated_min_sessions: int
    
    # Confirmed status thresholds
    confirmed_min_occurrences: int
    confirmed_min_trajectories: int
    confirmed_min_sessions: int
    confirmed_min_confidence: float

    @classmethod
    def load(cls) -> "PatternDetectionConfig":
        enabled_str = os.getenv("P18_PATTERN_DETECTION", "true").strip().lower()
        enabled = enabled_str in ("true", "1", "yes", "on", "enabled")
        
        fingerprint_version = os.getenv("P18_FINGERPRINT_VERSION", "fp-v1").strip()
        
        min_occ = int(os.getenv("P18_PATTERN_MIN_OCCURRENCES", "3"))
        min_traj = int(os.getenv("P18_PATTERN_MIN_TRAJECTORIES", "2"))
        
        val_min_occ = int(os.getenv("P18_PATTERN_VALIDATED_MIN_OCCURRENCES", "5"))
        val_min_traj = int(os.getenv("P18_PATTERN_VALIDATED_MIN_TRAJECTORIES", "3"))
        val_min_sess = int(os.getenv("P18_PATTERN_VALIDATED_MIN_SESSIONS", "2"))
        
        conf_min_occ = int(os.getenv("P18_PATTERN_CONFIRMED_MIN_OCCURRENCES", "10"))
        conf_min_traj = int(os.getenv("P18_PATTERN_CONFIRMED_MIN_TRAJECTORIES", "5"))
        conf_min_sess = int(os.getenv("P18_PATTERN_CONFIRMED_MIN_SESSIONS", "3"))
        conf_min_conf = float(os.getenv("P18_PATTERN_CONFIRMED_MIN_CONFIDENCE", "0.80"))

        return cls(
            enabled=enabled,
            fingerprint_version=fingerprint_version,
            min_occurrences=min_occ,
            min_trajectories=min_traj,
            validated_min_occurrences=val_min_occ,
            validated_min_trajectories=val_min_traj,
            validated_min_sessions=val_min_sess,
            confirmed_min_occurrences=conf_min_occ,
            confirmed_min_trajectories=conf_min_traj,
            confirmed_min_sessions=conf_min_sess,
            confirmed_min_confidence=conf_min_conf,
        )


def calculate_pattern_confidence(
    occurrence_count: int,
    distinct_trajectory_count: int,
    distinct_session_count: int,
) -> float:
    """
    Deterministic, reproducible confidence calculation for recurring failure patterns.
    Formula:
        Confidence in [0.0, 1.0]
        - Occurrence breadth (40% weight): min(1.0, occurrence_count / 10) * 0.40
        - Trajectory dispersion (35% weight): min(1.0, distinct_trajectory_count / 5) * 0.35
        - Session dispersion (25% weight): min(1.0, distinct_session_count / 3) * 0.25
    This reflects recurrence evidence across distinct boundaries, NOT causal certainty.
    """
    occ_score = min(1.0, max(0.0, occurrence_count / 10.0)) * 0.40
    traj_score = min(1.0, max(0.0, distinct_trajectory_count / 5.0)) * 0.35
    sess_score = min(1.0, max(0.0, distinct_session_count / 3.0)) * 0.25
    
    total = occ_score + traj_score + sess_score
    return round(min(1.0, max(0.0, total)), 4)


@dataclass(frozen=True)
class ReflectionConfig:
    """Immutable configuration for deterministic failure pattern reflection and root cause analysis."""
    enabled: bool
    reflection_version: str

    # Actionability thresholds
    medium_actionability_min_occurrences: int
    medium_actionability_min_trajectories: int
    high_actionability_min_occurrences: int
    high_actionability_min_trajectories: int
    high_actionability_min_confidence: float

    @classmethod
    def load(cls) -> "ReflectionConfig":
        enabled_str = os.getenv("P18_REFLECTION_ENABLED", "true").strip().lower()
        enabled = enabled_str in ("true", "1", "yes", "on", "enabled")

        reflection_version = os.getenv("P18_REFLECTION_VERSION", "reflection-v1").strip()

        med_occ = int(os.getenv("P18_REFLECTION_MED_OCCURRENCES", "5"))
        med_traj = int(os.getenv("P18_REFLECTION_MED_TRAJECTORIES", "3"))

        high_occ = int(os.getenv("P18_REFLECTION_HIGH_OCCURRENCES", "10"))
        high_traj = int(os.getenv("P18_REFLECTION_HIGH_TRAJECTORIES", "5"))
        high_conf = float(os.getenv("P18_REFLECTION_HIGH_CONFIDENCE", "0.80"))

        return cls(
            enabled=enabled,
            reflection_version=reflection_version,
            medium_actionability_min_occurrences=med_occ,
            medium_actionability_min_trajectories=med_traj,
            high_actionability_min_occurrences=high_occ,
            high_actionability_min_trajectories=high_traj,
            high_actionability_min_confidence=high_conf,
        )


def calculate_hypothesis_confidence(
    supporting_evidence_count: int,
    total_failures: int,
    counterevidence_count: int = 0,
) -> tuple[float, str]:
    """
    Deterministic, reproducible confidence calculation for a reflection hypothesis.
    Formula:
        supporting_ratio = min(1.0, supporting_evidence_count / max(1, total_failures))
        counter_penalty = counterevidence_count / max(1, supporting_evidence_count + counterevidence_count)
        confidence = supporting_ratio * (1.0 - 0.5 * counter_penalty)
    Returns:
        (confidence_score, basis_explanation)
    """
    if total_failures <= 0:
        return 0.0, "No failure evidence provided"

    supporting_ratio = min(1.0, max(0.0, supporting_evidence_count / float(total_failures)))
    denom = max(1, supporting_evidence_count + counterevidence_count)
    counter_penalty = max(0.0, min(1.0, counterevidence_count / float(denom)))

    score = supporting_ratio * (1.0 - 0.5 * counter_penalty)
    score = round(min(1.0, max(0.0, score)), 4)

    basis = (
        f"supporting_ratio={supporting_ratio:.2f} ({supporting_evidence_count}/{total_failures}), "
        f"counter_penalty={counter_penalty:.2f} ({counterevidence_count} counterexamples)"
    )
    return score, basis


def determine_actionability(
    occurrence_count: int,
    distinct_trajectory_count: int,
    confidence: float,
    config: Optional[ReflectionConfig] = None,
) -> str:
    """
    Determines actionability level ('LOW', 'MEDIUM', 'HIGH') strictly based on
    recurrence volume, trajectory spread, and statistical confidence.
    """
    cfg = config or ReflectionConfig.load()

    if (
        occurrence_count >= cfg.high_actionability_min_occurrences
        and distinct_trajectory_count >= cfg.high_actionability_min_trajectories
        and confidence >= cfg.high_actionability_min_confidence
    ):
        return "HIGH"

    if (
        occurrence_count >= cfg.medium_actionability_min_occurrences
        and distinct_trajectory_count >= cfg.medium_actionability_min_trajectories
    ):
        return "MEDIUM"

    return "LOW"


@dataclass(frozen=True)
class ProposalConfig:
    """Immutable configuration for deterministic improvement proposal synthesis."""
    enabled: bool = True
    proposal_version: int = 1
    max_critical_unknowns: int = 3

    @classmethod
    def load(cls) -> "ProposalConfig":
        enabled_str = os.getenv("P18_PROPOSALS_ENABLED", "true").strip().lower()
        enabled = enabled_str in ("true", "1", "yes", "on", "enabled")
        version = int(os.getenv("P18_PROPOSAL_VERSION", "1"))
        max_unknowns = int(os.getenv("P18_PROPOSAL_MAX_CRITICAL_UNKNOWNS", "3"))
        return cls(
            enabled=enabled,
            proposal_version=version,
            max_critical_unknowns=max_unknowns,
        )


def calculate_proposal_confidence(
    reflection_confidence: float,
    supporting_count: int = 5,
    counter_count: int = 0,
    risk_level: str = "LOW",
) -> tuple[float, str]:
    """
    Deterministic confidence calculation for an ImprovementProposal.
    Formula:
        base = reflection_confidence
        risk_penalty = 0.0 (LOW), 0.15 (MEDIUM), 0.35 (HIGH), 0.60 (CRITICAL)
        counter_penalty = counter_count / max(1, supporting_count + counter_count)
        score = base * (1.0 - 0.25 * risk_penalty) * (1.0 - 0.25 * counter_penalty)
    Returns:
        (confidence_score, basis_explanation)
    """
    risk_map = {"LOW": 0.0, "MEDIUM": 0.15, "HIGH": 0.35, "CRITICAL": 0.60}
    r_pen = risk_map.get(str(risk_level).upper(), 0.15)
    c_denom = max(1, supporting_count + counter_count)
    c_pen = min(1.0, max(0.0, counter_count / float(c_denom)))

    score = reflection_confidence * (1.0 - 0.25 * r_pen) * (1.0 - 0.25 * c_pen)
    score = round(min(1.0, max(0.0, score)), 4)

    basis = (
        f"reflection_confidence={reflection_confidence:.2f}, "
        f"risk_penalty={r_pen:.2f} ({risk_level}), "
        f"counter_penalty={c_pen:.2f} ({counter_count} counterexamples)"
    )
    return score, basis
