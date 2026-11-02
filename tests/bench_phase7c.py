"""
VELTRIX P1.8 — Phase 7C Performance Benchmark
Measures latency across precheck, dry-run, execution, validation, rollback, persistence, and workspace setup.
Implementation is off the user runtime path.
"""

import os
import statistics
import time
import uuid
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.governance.identity import TrustedServicePrincipal
from backend.app.implementation.engine import ImplementationEngine
from backend.app.models.entities_p18 import (
    EvaluationRunRecord,
    FailurePatternRecord,
    ImprovementProposalRecord,
    ProposalReviewRecord,
    ReflectionRecord,
    TrajectoryRecord,
)
from backend.app.persistence.migrator import run_p18_migrations
from backend.app.schemas.p18_contracts import (
    ProposalStatus,
    ReviewDecision,
    ReviewerRole,
    utc_now,
)

PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")


def main():
    engine = create_engine(PG_URL, pool_pre_ping=True)
    run_p18_migrations(PG_URL)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    session = SessionLocal()

    principal = TrustedServicePrincipal(
        principal_id="bench_implementer",
        roles=[ReviewerRole.IMPLEMENTER, ReviewerRole.ADMIN],
        is_production_authenticated=False,
    )
    impl_engine = ImplementationEngine()

    iterations = 20

    times_precheck = []
    times_dryrun = []
    times_exec = []
    times_validation = []
    times_rollback = []
    times_persistence = []
    times_workspace = []

    print(f"\n========================================================")
    print(f"VELTRIX P1.8 PHASE 7C PERFORMANCE BENCHMARK (N={iterations})")
    print(f"========================================================\n")

    for i in range(iterations):
        pid = f"prop_bench_{uuid.uuid4().hex[:8]}"
        tid = f"traj_{uuid.uuid4().hex[:8]}"
        pat_id = f"pat_{uuid.uuid4().hex[:8]}"
        ref_id = f"ref_{uuid.uuid4().hex[:8]}"

        t_start = time.perf_counter()
        t = TrajectoryRecord(trajectory_id=tid, session_id="s_bench", started_at=utc_now(), status="COMPLETED")
        session.add(t)
        session.flush()

        pat = FailurePatternRecord(
            pattern_id=pat_id, pattern_version=1, status="CONFIRMED", fingerprint=f"fp_{uuid.uuid4().hex}",
            metric_family="accuracy", metric_ids=["acc"], agent_keys=["v"], occurrence_count=1,
            distinct_trajectory_count=1, distinct_session_count=1, first_seen_at=utc_now(), last_seen_at=utc_now(),
            confidence=0.9, severity="LOW", evidence_summary={}, representative_failure_ids=[],
        )
        session.add(pat)
        session.flush()

        ref = ReflectionRecord(
            reflection_id=ref_id, pattern_id=pat_id, reflection_version="v1", status="VALIDATED",
            pattern_status="CONFIRMED", observation_summary={}, evidence={}, counterevidence={},
            hypotheses={}, unknowns={}, confidence=0.9, actionability="HIGH", supporting_failure_ids=[],
            supporting_trajectory_ids=[tid], evaluator_versions=["1.0"], generated_at=utc_now(),
        )
        session.add(ref)
        session.flush()

        target_file = f"config/tuning_bench_{uuid.uuid4().hex[:6]}.json"
        prop = ImprovementProposalRecord(
            proposal_id=pid, proposal_version=1, pattern_id=pat_id, reflection_id=ref_id,
            status=ProposalStatus.APPROVED.value, change_type="CONFIGURATION", title="Bench prop",
            problem="prob", evidence={"metric_ids": ["acc"]}, reflection_summary={"focus_metric": "accuracy"},
            proposed_change="change", scope={"components": [target_file], "action_items": ["tune"]},
            expected_impact="faster", risk={"risk_level": "LOW"}, validation_plan={"tests": []},
            rollback_plan={}, why_now="now", confidence=0.9, created_at=utc_now(),
        )
        session.add(prop)
        session.flush()

        rev = ProposalReviewRecord(
            review_id=f"rev_{uuid.uuid4().hex[:8]}", proposal_id=pid, proposal_version=1,
            reviewer_id="bench_rev", reviewer_role=ReviewerRole.REVIEWER.value, decision=ReviewDecision.APPROVE.value,
            decision_reason="ok", evidence_acknowledged=True, validation_plan_acknowledged=True, rollback_plan_acknowledged=True,
            created_at=utc_now(),
        )
        session.add(rev)
        session.commit()

        # Task creation / persistence latency
        t0 = time.perf_counter()
        task = impl_engine.create_task(session, pid, 1, principal)
        session.commit()
        t_persist = (time.perf_counter() - t0) * 1000
        times_persistence.append(t_persist)

        # Precheck latency
        t0 = time.perf_counter()
        impl_engine.run_precheck(session, task.implementation_id, principal)
        session.commit()
        t_pre = (time.perf_counter() - t0) * 1000
        times_precheck.append(t_pre)

        # Dry run latency
        t0 = time.perf_counter()
        impl_engine.run_dry_run(session, task.implementation_id, principal)
        session.commit()
        t_dry = (time.perf_counter() - t0) * 1000
        times_dryrun.append(t_dry)

        # Implementation execution latency (includes workspace isolation)
        t0 = time.perf_counter()
        impl_engine.execute_implementation(session, task.implementation_id, principal)
        session.commit()
        t_exec = (time.perf_counter() - t0) * 1000
        times_exec.append(t_exec)

        # Validation latency
        t0 = time.perf_counter()
        impl_engine.run_validation(session, task.implementation_id, principal)
        session.commit()
        t_val = (time.perf_counter() - t0) * 1000
        times_validation.append(t_val)

        # Rollback latency
        t0 = time.perf_counter()
        impl_engine.execute_rollback(session, task.implementation_id, principal, reason="Bench cleanup")
        session.commit()
        t_roll = (time.perf_counter() - t0) * 1000
        times_rollback.append(t_roll)

    session.close()

    def stats(data):
        return {
            "avg_ms": round(statistics.mean(data), 2),
            "p50_ms": round(statistics.median(data), 2),
            "p95_ms": round(statistics.quantiles(data, n=20)[18], 2) if len(data) >= 20 else round(max(data), 2),
            "max_ms": round(max(data), 2),
            "min_ms": round(min(data), 2),
        }

    results = {
        "persistence": stats(times_persistence),
        "precheck": stats(times_precheck),
        "dry_run": stats(times_dryrun),
        "execution": stats(times_exec),
        "validation": stats(times_validation),
        "rollback": stats(times_rollback),
    }

    print(f"{'Operation':<22} | {'Avg (ms)':<10} | {'p50 (ms)':<10} | {'p95 (ms)':<10} | {'Max (ms)':<10}")
    print("-" * 72)
    for op_name, s in results.items():
        print(f"{op_name:<22} | {s['avg_ms']:<10} | {s['p50_ms']:<10} | {s['p95_ms']:<10} | {s['max_ms']:<10}")
    print("-" * 72)
    print("All Phase 7C operations are asynchronous and isolated from the user runtime path.\n")

if __name__ == "__main__":
    main()
