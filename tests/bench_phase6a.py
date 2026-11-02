"""
VELTRIX P1.8 — Phase 6A Performance Benchmark
Measures latency and throughput of:
1. Fingerprint generation
2. Failure persistence
3. Pattern lookup
4. Pattern update
5. Membership persistence
6. End-to-end detection latency
7. Batch detection throughput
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

from backend.app.intelligence.fingerprinting import build_failure_fingerprint
from backend.app.intelligence.pattern_detector import PatternDetector
from backend.app.models.entities_p18 import EvaluationRunRecord, TrajectoryRecord
from backend.app.persistence.migrator import run_p18_migrations
from backend.app.repositories.failure_pattern_repository import FailurePatternRepository


PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")


def run_benchmark():
    engine = create_engine(PG_URL, pool_pre_ping=True)
    run_p18_migrations(PG_URL)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    print("==================================================")
    print("VELTRIX P1.8 — PHASE 6A PERFORMANCE BENCHMARK")
    print("==================================================")

    # 1. Fingerprint Generation Latency (10,000 iterations)
    N_FP = 10000
    t0 = time.perf_counter()
    for _ in range(N_FP):
        build_failure_fingerprint(
            metric_id="M-TOL-02",
            metric_family="tool",
            evaluator_version="deterministic-v1",
            failure_class="TOOL_TIMEOUT",
            agent_key="byte",
            tool_name="web_search",
        )
    t_fp_total = (time.perf_counter() - t0) * 1000.0
    avg_fp_ms = t_fp_total / N_FP
    print(f"1. Fingerprint Generation: {avg_fp_ms * 1000.0:.2f} µs/op ({N_FP:,} runs in {t_fp_total:.2f} ms)")

    # Setup parent records for DB operations
    session = SessionLocal()
    detector = PatternDetector()
    repo = FailurePatternRepository(session)

    try:
        # Create test trajectories and evaluation runs
        N_RUNS = 200
        traj_ids = [f"bench_traj_{uuid.uuid4().hex[:8]}" for _ in range(N_RUNS)]
        eval_ids = []
        for tid in traj_ids:
            eid = f"bench_eval_{uuid.uuid4().hex[:8]}"
            eval_ids.append(eid)
            session.add(EvaluationRunRecord(
                evaluation_id=eid,
                trajectory_id=tid,
                evaluator_version="deterministic-v1",
                status="COMPLETED",
                evaluation_type="DETERMINISTIC",
            ))
        session.commit()

        # 2. Failure Record Persistence Latency (200 records)
        record_latencies = []
        records = []
        for i in range(N_RUNS):
            t0 = time.perf_counter()
            rec = detector.record_failure(
                session=session,
                evaluation_id=eval_ids[i],
                trajectory_id=traj_ids[i],
                metric_id="M-BENCH-01",
                metric_family="tool",
                evaluator_version="deterministic-v1",
                tool_name="fast_cache",
            )
            session.commit()
            lat = (time.perf_counter() - t0) * 1000.0
            record_latencies.append(lat)
            records.append(rec)

        p50_rec = statistics.median(record_latencies)
        p95_rec = sorted(record_latencies)[int(len(record_latencies) * 0.95)]
        print(f"2. Failure Persistence:    p50 = {p50_rec:.3f} ms, p95 = {p95_rec:.3f} ms")

        # 3. Pattern Lookup Latency
        lookup_latencies = []
        fp = records[0].fingerprint
        for _ in range(500):
            t0 = time.perf_counter()
            p = repo.get_pattern_by_fingerprint(fp)
            lat = (time.perf_counter() - t0) * 1000.0
            lookup_latencies.append(lat)
        p50_lookup = statistics.median(lookup_latencies)
        print(f"3. Pattern Lookup:         p50 = {p50_lookup:.3f} ms")

        # 4 & 5. End-to-End Detection & Aggregation Latency
        e2e_latencies = []
        for i in range(N_RUNS):
            t0 = time.perf_counter()
            detector.process_failure(session, records[i])
            session.commit()
            lat = (time.perf_counter() - t0) * 1000.0
            e2e_latencies.append(lat)

        p50_e2e = statistics.median(e2e_latencies)
        p95_e2e = sorted(e2e_latencies)[int(len(e2e_latencies) * 0.95)]
        print(f"4. Pattern Process & E2E:  p50 = {p50_e2e:.3f} ms, p95 = {p95_e2e:.3f} ms")

        # 6. Throughput Calculation
        total_time_s = sum(e2e_latencies) / 1000.0
        throughput = N_RUNS / total_time_s if total_time_s > 0 else 0
        print(f"5. Detection Throughput:   {throughput:.1f} failures/sec processed")

    finally:
        session.close()

    print("==================================================")
    print("PHASE 6A BENCHMARK COMPLETE — OFF CRITICAL PATH")
    print("==================================================")


if __name__ == "__main__":
    run_benchmark()
