import os
import statistics
import time
import uuid

os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")
os.environ["P18_EVALUATION"] = "true"

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from backend.app.evaluation.constants import DEFAULT_EVALUATOR_VERSION
from backend.app.repositories.evaluation_repository import EvaluationRepository
from backend.app.sessions.manager import SessionManager
from backend.app.workers.evaluation_worker import EvaluationWorker

PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")
engine = create_engine(PG_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

# 1. Trajectory completion & evaluation job creation overhead (SessionManager complete_trajectory)
sm = SessionManager()
creation_latencies = []
for _ in range(50):
    sid = f"sess_perf_{uuid.uuid4().hex[:8]}"
    tid = f"{sid}_t1"
    t0 = time.perf_counter()
    sm.complete_trajectory(session_id=sid, trajectory_id=tid)
    t1 = time.perf_counter()
    creation_latencies.append((t1 - t0) * 1000)

# 2. Direct DB Insertion Latency (EvaluationRepository enqueue_run + commit)
db_insert_latencies = []
runs = []
with SessionLocal() as s:
    repo = EvaluationRepository(s)
    for _ in range(50):
        tid = f"perf_traj_{uuid.uuid4().hex[:8]}"
        t0 = time.perf_counter()
        run = repo.enqueue_run(tid, DEFAULT_EVALUATOR_VERSION)
        s.commit()
        t1 = time.perf_counter()
        db_insert_latencies.append((t1 - t0) * 1000)
        runs.append(run.evaluation_id)

# 3. Worker Claim Latency (EvaluationRepository claim_next_run with FOR UPDATE SKIP LOCKED)
claim_latencies = []
with SessionLocal() as s:
    repo = EvaluationRepository(s)
    for _ in range(50):
        t0 = time.perf_counter()
        claimed = repo.claim_next_run(worker_id="perf_worker", batch_size=1)
        s.commit()
        t1 = time.perf_counter()
        claim_latencies.append((t1 - t0) * 1000)

# 4. Worker Startup Overhead (Instantiation and loop readiness)
startup_latencies = []
for i in range(50):
    t0 = time.perf_counter()
    worker = EvaluationWorker(worker_id=f"perf_worker_{i}", session_factory=SessionLocal)
    t1 = time.perf_counter()
    startup_latencies.append((t1 - t0) * 1000)

print("=== Phase 4A Performance Benchmark Results ===")
print(f"Evaluation Job Creation Overhead: avg={statistics.mean(creation_latencies):.3f}ms, p50={statistics.median(creation_latencies):.3f}ms, p99={max(creation_latencies):.3f}ms")
print(f"DB Insertion Latency:             avg={statistics.mean(db_insert_latencies):.3f}ms, p50={statistics.median(db_insert_latencies):.3f}ms, p99={max(db_insert_latencies):.3f}ms")
print(f"Worker Claim Latency:             avg={statistics.mean(claim_latencies):.3f}ms, p50={statistics.median(claim_latencies):.3f}ms, p99={max(claim_latencies):.3f}ms")
print(f"Worker Startup Overhead:          avg={statistics.mean(startup_latencies):.4f}ms, p50={statistics.median(startup_latencies):.4f}ms, p99={max(startup_latencies):.4f}ms")
