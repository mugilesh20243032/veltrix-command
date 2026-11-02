"""
VELTRIX P1.8 — Phase 4B Performance Benchmark
Measures:
1. Evaluator registry initialization latency
2. Evaluation context construction latency
3. Per-trajectory evaluation duration (all 41+ metrics)
4. Per-metric evaluation duration
5. Persistence latency (EvaluationRepository.complete_run)
6. Total evaluation worker lifecycle latency
"""

import asyncio
from datetime import datetime, timezone
import os
import statistics
import time
import uuid

os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")
os.environ["P18_EVALUATION"] = "true"

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.evaluation.constants import DEFAULT_EVALUATOR_VERSION
from backend.app.evaluation.context import EvaluationContext
from backend.app.evaluation.engine import EvaluationEngine
from backend.app.evaluation.registry import EvaluatorRegistry, global_evaluator_registry
from backend.app.models.entities_p18 import TrajectoryRecord, TrajectoryEventRecord
from backend.app.repositories.evaluation_repository import EvaluationRepository
from backend.app.repositories.trajectory_repository import TrajectoryRepository
from backend.app.workers.evaluation_worker import EvaluationWorker

PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")
engine = create_engine(PG_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

# 1. Evaluator Registry Initialization Latency
init_latencies = []
for _ in range(50):
    t0 = time.perf_counter()
    reg = EvaluatorRegistry()
    t1 = time.perf_counter()
    init_latencies.append((t1 - t0) * 1000)

# 2. Evaluation Context Construction Latency
mock_traj = {
    "trajectory_id": "bench_traj_01",
    "session_id": "bench_sess_01",
    "raw_input": "How much VRAM is in use?",
    "normalized_input": "how much vram is in use",
    "intent": "HARDWARE_TELEMETRY",
    "final_agent_key": "byte",
    "response": "You are using 3.47 GB of VRAM.",
    "guard_status": "PASS",
    "events": [
        {"event_type": "request.received", "raw_input": "How much VRAM is in use?", "event_id": "e1"},
        {"event_type": "routing.decided", "agent_key": "byte", "event_id": "e2"},
        {"event_type": "tool.completed", "tool_name": "vram_quantization_analyzer", "tool_result": {"vram_status": {"used_gb": 3.47, "total_gb": 4.0}}, "event_id": "e3"},
    ],
}
ctx_latencies = []
for _ in range(50):
    t0 = time.perf_counter()
    ctx = EvaluationContext.from_dict(mock_traj)
    t1 = time.perf_counter()
    ctx_latencies.append((t1 - t0) * 1000)

# 3. Per-Trajectory Evaluation Duration (All metrics)
eval_engine = EvaluationEngine(global_evaluator_registry)
trajectory_eval_latencies = []
for _ in range(50):
    t0 = time.perf_counter()
    results = eval_engine.evaluate_context(ctx)
    t1 = time.perf_counter()
    trajectory_eval_latencies.append((t1 - t0) * 1000)

# 4. Per-Metric Evaluation Duration
per_metric_latencies = {}
for entry in global_evaluator_registry.list_entries():
    m_latencies = []
    for _ in range(20):
        t0 = time.perf_counter()
        entry.evaluator_instance.evaluate(ctx)
        t1 = time.perf_counter()
        m_latencies.append((t1 - t0) * 1000)
    per_metric_latencies[entry.metric_id] = statistics.mean(m_latencies)

# 5. Persistence Latency (complete_run + atomic flush)
persist_latencies = []
runs = []
with SessionLocal() as s:
    eval_repo = EvaluationRepository(s)
    for _ in range(50):
        tid = f"bench_persist_{uuid.uuid4().hex[:8]}"
        run = eval_repo.enqueue_run(tid, DEFAULT_EVALUATOR_VERSION)
        s.commit()
        runs.append((run.evaluation_id, tid))

with SessionLocal() as s:
    eval_repo = EvaluationRepository(s)
    for eval_id, tid in runs:
        res_dicts = eval_engine.evaluate_context(ctx, evaluation_id=eval_id)
        t0 = time.perf_counter()
        eval_repo.complete_run(eval_id, res_dicts)
        s.commit()
        t1 = time.perf_counter()
        persist_latencies.append((t1 - t0) * 1000)

# 6. Total Evaluation Worker Lifecycle Latency (single batch cycle end-to-end)
worker_latencies = []
async def measure_worker():
    worker = EvaluationWorker(worker_id="bench_worker", session_factory=SessionLocal)
    with SessionLocal() as s:
        traj_repo = TrajectoryRepository(s)
        eval_repo = EvaluationRepository(s)
        for _ in range(20):
            tid = f"bench_worker_traj_{uuid.uuid4().hex[:8]}"
            sid = f"bench_worker_sess_{uuid.uuid4().hex[:8]}"
            traj_repo.upsert_trajectory_summary(
                trajectory_id=tid,
                session_id=sid,
                raw_input="Telemetry query",
                final_agent_key="byte",
                response="Using 3.47 GB VRAM",
                guard_status="PASS",
            )
            run = eval_repo.enqueue_run(tid, DEFAULT_EVALUATOR_VERSION)
            s.commit()

            t0 = time.perf_counter()
            processed = await worker.run_single_cycle()
            t1 = time.perf_counter()
            assert processed is True
            worker_latencies.append((t1 - t0) * 1000)

asyncio.run(measure_worker())

print("=== Phase 4B Performance Benchmark Results ===")
print(f"Evaluator Registry Init:      avg={statistics.mean(init_latencies):.3f}ms, p50={statistics.median(init_latencies):.3f}ms, p99={max(init_latencies):.3f}ms")
print(f"Context Construction:         avg={statistics.mean(ctx_latencies):.4f}ms, p50={statistics.median(ctx_latencies):.4f}ms, p99={max(ctx_latencies):.4f}ms")
print(f"Per-Trajectory Evaluation:    avg={statistics.mean(trajectory_eval_latencies):.3f}ms, p50={statistics.median(trajectory_eval_latencies):.3f}ms, p99={max(trajectory_eval_latencies):.3f}ms")
print(f"Results Persistence Latency:  avg={statistics.mean(persist_latencies):.3f}ms, p50={statistics.median(persist_latencies):.3f}ms, p99={max(persist_latencies):.3f}ms")
print(f"Total Worker Cycle Latency:   avg={statistics.mean(worker_latencies):.3f}ms, p50={statistics.median(worker_latencies):.3f}ms, p99={max(worker_latencies):.3f}ms")
print(f"Average Per-Metric Duration:  avg={statistics.mean(per_metric_latencies.values()):.4f}ms (across {len(per_metric_latencies)} metrics)")
