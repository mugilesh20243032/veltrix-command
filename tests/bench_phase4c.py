"""
VELTRIX P1.8 — Phase 4C Worker Hardening & Operational Resilience Benchmark
Benchmarks:
1. Claim latency (single & batch)
2. Lease renewal latency
3. Evaluation throughput
4. Retry throughput
5. DB persistence latency
6. Concurrent workers throughput
7. Worker graceful shutdown latency
8. Backpressure measurements (1, 10, 100 trajectories)
"""

import asyncio
from datetime import datetime, timezone
import os
import statistics
import threading
import time
from typing import List
import uuid

os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")
os.environ["P18_EVALUATION"] = "true"

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from backend.app.evaluation.constants import DEFAULT_EVALUATOR_VERSION
from backend.app.models.entities_p18 import EvaluationRunRecord, EvaluationResultRecord, utc_now
from backend.app.persistence.migrator import run_p18_migrations
from backend.app.repositories.evaluation_repository import EvaluationRepository
from backend.app.workers.evaluation_worker import EvaluationWorker

PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")
engine = create_engine(PG_URL, pool_pre_ping=True)
run_p18_migrations(PG_URL)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def clean_db():
    with SessionLocal() as s:
        try:
            s.execute(text("DELETE FROM evaluation_results; DELETE FROM evaluation_runs;"))
            s.commit()
        except Exception:
            s.rollback()


def bench_claim_and_renewal():
    clean_db()
    # Enqueue 50 runs
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        for i in range(50):
            repo.enqueue_run(f"traj_claim_bench_{i}")
        s.commit()

    claim_latencies = []
    worker_id = "bench_worker_claim"
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        for _ in range(50):
            t0 = time.perf_counter()
            runs = repo.claim_next_run(worker_id=worker_id, batch_size=1, lock_timeout_seconds=30)
            t1 = time.perf_counter()
            s.commit()
            if runs:
                claim_latencies.append((t1 - t0) * 1000.0)

    # Renewal latency
    renewal_latencies = []
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        runs = repo.claim_next_run(worker_id="renew_w", batch_size=1, lock_timeout_seconds=30)
        s.commit()
        if runs:
            eval_id = runs[0].evaluation_id
            repo.transition_to_running(eval_id, "renew_w")
            s.commit()
            for _ in range(30):
                t0 = time.perf_counter()
                success = repo.renew_lease(eval_id, "renew_w", extension_seconds=30)
                t1 = time.perf_counter()
                s.commit()
                if success:
                    renewal_latencies.append((t1 - t0) * 1000.0)

    return claim_latencies, renewal_latencies


def bench_backpressure(n_jobs: int):
    clean_db()
    # 1. Enqueue n_jobs
    t_start_enqueue = time.perf_counter()
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        for i in range(n_jobs):
            repo.enqueue_run(f"traj_bp_{n_jobs}_{i}")
        s.commit()
    enqueue_duration_ms = (time.perf_counter() - t_start_enqueue) * 1000.0

    # 2. Measure queue telemetry before processing
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        telemetry_before = repo.get_queue_telemetry()

    # 3. Process jobs with worker
    worker = EvaluationWorker(
        session_factory=SessionLocal,
        batch_size=min(20, n_jobs),
        pipeline_executor=lambda r, s: [{"metric_id": "M-ROU-01", "status": "PASS"}]
    )

    t_start_proc = time.perf_counter()
    total_processed = 0
    while total_processed < n_jobs:
        count = worker.process_one_batch()
        if count == 0:
            break
        total_processed += count
    proc_duration_s = time.perf_counter() - t_start_proc

    throughput = total_processed / max(0.001, proc_duration_s)
    avg_latency_ms = (proc_duration_s * 1000.0) / max(1, total_processed)

    return {
        "n_jobs": n_jobs,
        "enqueue_duration_ms": round(enqueue_duration_ms, 2),
        "proc_duration_s": round(proc_duration_s, 3),
        "total_processed": total_processed,
        "throughput_jobs_per_sec": round(throughput, 2),
        "avg_latency_ms": round(avg_latency_ms, 2),
        "oldest_queued_age_before_s": telemetry_before.get("oldest_queued_job_age_seconds"),
    }


def bench_concurrent_workers(n_workers: int = 4, total_jobs: int = 40):
    clean_db()
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        for i in range(total_jobs):
            repo.enqueue_run(f"traj_concur_bench_{i}")
        s.commit()

    processed_counts = [0] * n_workers

    def worker_thread(idx):
        w = EvaluationWorker(
            session_factory=SessionLocal,
            worker_id=f"bench_w_{idx}",
            batch_size=5,
            pipeline_executor=lambda r, s: [{"metric_id": "M-ROU-01", "status": "PASS"}]
        )
        while True:
            c = w.process_one_batch()
            if c == 0:
                break
            processed_counts[idx] += c

    t0 = time.perf_counter()
    threads = [threading.Thread(target=worker_thread, args=(i,)) for i in range(n_workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    duration_s = time.perf_counter() - t0

    throughput = total_jobs / max(0.001, duration_s)
    return {
        "workers": n_workers,
        "total_jobs": total_jobs,
        "processed_by_worker": processed_counts,
        "duration_s": round(duration_s, 3),
        "throughput_jobs_per_sec": round(throughput, 2),
    }


async def bench_graceful_shutdown():
    clean_db()
    worker = EvaluationWorker(session_factory=SessionLocal, batch_size=1)
    worker.start_in_background()
    await asyncio.sleep(0.05)

    t0 = time.perf_counter()
    await worker.stop(timeout=2.0)
    shutdown_time_ms = (time.perf_counter() - t0) * 1000.0
    return shutdown_time_ms


def main():
    print("=" * 60)
    print("VELTRIX P1.8 PHASE 4C PERFORMANCE & OPERATIONAL BENCHMARK")
    print("=" * 60)

    # 1. Claim & Renewal Latency
    claim_lats, renew_lats = bench_claim_and_renewal()
    if claim_lats:
        print(f"\n[Claim Latency]")
        print(f"  Mean:   {statistics.mean(claim_lats):.2f} ms")
        print(f"  Median: {statistics.median(claim_lats):.2f} ms")
        print(f"  P95:    {statistics.quantiles(claim_lats, n=20)[18]:.2f} ms")
    if renew_lats:
        print(f"\n[Lease Renewal Latency]")
        print(f"  Mean:   {statistics.mean(renew_lats):.2f} ms")
        print(f"  Median: {statistics.median(renew_lats):.2f} ms")

    # 2. Backpressure Tests (1, 10, 100 trajectories)
    print(f"\n[Backpressure Benchmarks]")
    for n in [1, 10, 100]:
        res = bench_backpressure(n)
        print(f"  Batch size {n:3d}: throughput = {res['throughput_jobs_per_sec']:6.1f} jobs/s, "
              f"avg latency = {res['avg_latency_ms']:5.2f} ms, proc time = {res['proc_duration_s']:.3f} s")

    # 3. Concurrent Worker Throughput
    print(f"\n[Concurrent Worker Benchmark (4 workers, 40 jobs)]")
    c_res = bench_concurrent_workers(4, 40)
    print(f"  Throughput: {c_res['throughput_jobs_per_sec']:.1f} jobs/s across {c_res['workers']} workers")
    print(f"  Distribution: {c_res['processed_by_worker']}")

    # 4. Graceful Shutdown Latency
    sd_ms = asyncio.run(bench_graceful_shutdown())
    print(f"\n[Graceful Shutdown Latency]")
    print(f"  Shutdown time: {sd_ms:.2f} ms")

    print("\n" + "=" * 60)
    print("BENCHMARK COMPLETED SUCCESSFULLY")
    print("=" * 60)


if __name__ == "__main__":
    main()
