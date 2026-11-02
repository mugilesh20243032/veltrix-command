"""
VELTRIX P1.8 — Phase 6B Performance Benchmark
Measures latency and throughput of:
1. Context construction
2. Evidence retrieval
3. Counterevidence search
4. Deterministic hypothesis synthesis
5. Reflection persistence
6. End-to-end reflection latency
"""

from datetime import datetime, timezone
import os
import statistics
import sys
import time
import uuid

sys.path.insert(0, os.path.abspath("."))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.intelligence.reflection_engine import ReflectionEngine
from backend.app.models.entities_p18 import (
    EvaluationRunRecord,
    FailurePatternRecord,
    FailureRecordModel,
    ReflectionRecord,
    TrajectoryRecord,
)
from backend.app.persistence.migrator import run_p18_migrations
from backend.app.repositories.failure_pattern_repository import FailurePatternRepository
from backend.app.repositories.reflection_repository import ReflectionRepository


PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")


def utc_now():
    return datetime.now(timezone.utc)


def run_benchmark():
    engine = create_engine(PG_URL, pool_pre_ping=True)
    run_p18_migrations(PG_URL)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    print("==================================================")
    print("VELTRIX P1.8 — PHASE 6B PERFORMANCE BENCHMARK")
    print("==================================================")

    session = SessionLocal()
    pat_repo = FailurePatternRepository(session)
    refl_engine = ReflectionEngine()

    try:
        # Pre-seed a mature confirmed pattern with 50 failures across 10 trajectories
        N_FAILURES = 50
        N_TRAJ = 10
        traj_ids = [f"bench_refl_traj_{uuid.uuid4().hex[:8]}" for _ in range(N_TRAJ)]
        eval_runs = {}

        for tid in traj_ids:
            sid = f"sess_{tid}"
            eid = f"eval_{uuid.uuid4().hex[:8]}"
            session.add(TrajectoryRecord(
                trajectory_id=tid,
                session_id=sid,
                turn_id=1,
                started_at=utc_now(),
                completed_at=utc_now(),
                final_agent_key="byte",
                status="COMPLETED",
            ))
            session.add(EvaluationRunRecord(
                evaluation_id=eid,
                trajectory_id=tid,
                evaluator_version="deterministic-v1",
                status="COMPLETED",
                evaluation_type="DETERMINISTIC",
            ))
            eval_runs[tid] = (sid, eid)
        session.commit()

        pat_id = f"pat_bench_{uuid.uuid4().hex[:8]}"
        fp = f"fp_v1_bench_{uuid.uuid4().hex[:16]}"
        failures = []

        for i in range(N_FAILURES):
            tid = traj_ids[i % len(traj_ids)]
            sid, eid = eval_runs[tid]
            f_rec = FailureRecordModel(
                failure_id=f"fail_bench_{uuid.uuid4().hex[:8]}",
                evaluation_id=eid,
                trajectory_id=tid,
                session_id=sid,
                turn_id=1,
                metric_id=f"M-BENCH-TOL_{i // len(traj_ids)}",
                metric_family="TOOL_USAGE",
                evaluator_version="deterministic-v1",
                agent_key="byte",
                severity="HIGH",
                failure_status="OPEN",
                failure_class="TOOL_EXECUTION_FAILURE",
                fingerprint_version="fp-v1",
                fingerprint=fp,
                evidence_references=["tool:vram_analyzer", "guard:G-R01"],
                failure_metadata={"tool_name": "vram_analyzer", "guard_check_id": "G-R01", "duration_ms": 12.5},
                occurred_at=utc_now(),
                created_at=utc_now(),
            )
            saved_f = pat_repo.save_failure_record(f_rec)
            failures.append(saved_f)

        pat = FailurePatternRecord(
            pattern_id=pat_id,
            pattern_version=1,
            status="CONFIRMED",
            fingerprint=fp,
            metric_family="TOOL_USAGE",
            metric_ids=["M-BENCH-TOL_0"],
            agent_keys=["byte"],
            occurrence_count=N_FAILURES,
            distinct_trajectory_count=N_TRAJ,
            distinct_session_count=N_TRAJ,
            first_seen_at=utc_now(),
            last_seen_at=utc_now(),
            confidence=0.92,
            severity="HIGH",
            evidence_summary={"tool": "vram_analyzer"},
            representative_failure_ids=[f.failure_id for f in failures[:5]],
            created_at=utc_now(),
            updated_at=utc_now(),
        )
        saved_pat = pat_repo.save_pattern(pat)
        for f in failures:
            pat_repo.add_membership(saved_pat.pattern_id, f.failure_id)
        session.commit()

        # 1. Context Construction Latency (N=50 runs)
        N_ITER = 50
        ctx_latencies = []
        for _ in range(N_ITER):
            t0 = time.perf_counter()
            ctx = refl_engine.build_context(session, pat_id)
            ctx_latencies.append((time.perf_counter() - t0) * 1000.0)

        avg_ctx = statistics.mean(ctx_latencies)
        p50_ctx = statistics.median(ctx_latencies)
        p95_ctx = sorted(ctx_latencies)[int(len(ctx_latencies) * 0.95)]
        print(f"1. Context Construction: avg={avg_ctx:.3f} ms, p50={p50_ctx:.3f} ms, p95={p95_ctx:.3f} ms")

        # 2. Evidence Retrieval Latency
        ev_latencies = []
        for _ in range(N_ITER):
            t0 = time.perf_counter()
            ev = refl_engine.gather_evidence(ctx)
            ev_latencies.append((time.perf_counter() - t0) * 1000.0)

        avg_ev = statistics.mean(ev_latencies)
        p50_ev = statistics.median(ev_latencies)
        print(f"2. Evidence Retrieval:   avg={avg_ev:.3f} ms, p50={p50_ev:.3f} ms")

        # 3. Counterevidence Search Latency
        counter_latencies = []
        for _ in range(N_ITER):
            t0 = time.perf_counter()
            ce = refl_engine.evaluate_counterevidence(ctx)
            counter_latencies.append((time.perf_counter() - t0) * 1000.0)

        avg_ce = statistics.mean(counter_latencies)
        p50_ce = statistics.median(counter_latencies)
        print(f"3. Counterevidence Eval: avg={avg_ce:.3f} ms, p50={p50_ce:.3f} ms")

        # 4. Deterministic Synthesis Latency (Hypotheses + Observations + Unknowns)
        synth_latencies = []
        for _ in range(N_ITER):
            t0 = time.perf_counter()
            obs = refl_engine.synthesize_observations(ctx)
            hyp = refl_engine.generate_hypotheses(ctx, ev, ce)
            unk = refl_engine.identify_unknowns(ctx)
            synth_latencies.append((time.perf_counter() - t0) * 1000.0)

        avg_synth = statistics.mean(synth_latencies)
        p50_synth = statistics.median(synth_latencies)
        print(f"4. Synthesis (Pure CPU): avg={avg_synth:.3f} ms, p50={p50_synth:.3f} ms")

        # 5. Reflection Persistence Latency
        refl_repo = ReflectionRepository(session)
        persist_latencies = []
        for i in range(N_ITER):
            t0 = time.perf_counter()
            refl_record = ReflectionRecord(
                reflection_id=f"refl_bench_{uuid.uuid4().hex[:8]}",
                pattern_id=pat_id,
                reflection_version=f"reflection-bench-{i}",
                status="CREATED",
                generated_at=utc_now(),
                pattern_status="CONFIRMED",
                observation_summary={"items": obs},
                evidence=ev,
                counterevidence=ce,
                hypotheses=hyp,
                unknowns=unk,
                confidence=0.88,
                actionability="HIGH",
                supporting_failure_ids=[f.failure_id for f in failures[:5]],
                supporting_trajectory_ids=traj_ids,
                evaluator_versions=["deterministic-v1"],
            )
            refl_repo.save_reflection(refl_record)
            session.commit()
            persist_latencies.append((time.perf_counter() - t0) * 1000.0)

        avg_pers = statistics.mean(persist_latencies)
        p50_pers = statistics.median(persist_latencies)
        print(f"5. Record Persistence:   avg={avg_pers:.3f} ms, p50={p50_pers:.3f} ms")

        # 6. End-to-End Reflection Latency (Full Cycle)
        e2e_latencies = []
        for i in range(25):
            t0 = time.perf_counter()
            refl_engine.reflect_on_pattern(session, pat_id, force=True)
            session.commit()
            e2e_latencies.append((time.perf_counter() - t0) * 1000.0)

        avg_e2e = statistics.mean(e2e_latencies)
        p50_e2e = statistics.median(e2e_latencies)
        p95_e2e = sorted(e2e_latencies)[int(len(e2e_latencies) * 0.95)]
        print(f"6. End-to-End Reflection:avg={avg_e2e:.3f} ms, p50={p50_e2e:.3f} ms, p95={p95_e2e:.3f} ms")

        print("==================================================")
        print("ALL BENCHMARKS COMPLETED SUCCESSFULLY")
        print("==================================================")

    finally:
        session.close()


if __name__ == "__main__":
    run_benchmark()
