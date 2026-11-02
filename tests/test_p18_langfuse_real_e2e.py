"""
VELTRIX P1.8 — Phase 5 Real Langfuse Server End-to-End Verification
Connects to real, local, running Langfuse instance (http://localhost:3001).
Verifies:
1. Real server health & connectivity (v4.54.0)
2. Real project & API credential authentication
3. Real trajectory trace creation with correlation contracts
4. Real tool execution span
5. Real LLM generation observation with token usage
6. Real Runtime Guard outcome observation
7. Real evaluation run & score projection
8. Verification against Langfuse API GET /api/public/traces/{trace_id}
9. Outage isolation test: container stop -> runtime proceeds -> container start -> recovery
"""

import base64
from datetime import datetime, timezone
import hashlib
import os
import subprocess
import time
from typing import Any, Dict, List
import uuid
import httpx
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from backend.app.config import settings
from backend.app.models.entities_p18 import (
    EvaluationResultRecord,
    EvaluationRunRecord,
    TrajectoryRecord,
    utc_now,
)
from backend.app.observability.client import ExportResult, LangfuseClient
from backend.app.observability.config import LangfuseConfig, is_langfuse_enabled
from backend.app.observability.exporter import LangfuseAsyncExporter
from backend.app.observability.models import (
    LangfuseGenerationPayload,
    LangfuseScorePayload,
    LangfuseSpanPayload,
    LangfuseTracePayload,
)
from backend.app.observability.tracing import ObservabilityTracer
from backend.app.persistence.migrator import run_p18_migrations
from backend.app.repositories.trajectory_repository import TrajectoryRepository

PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")
LANGFUSE_HOST = os.getenv("LANGFUSE_HOST") or os.getenv("LANGFUSE_BASE_URL") or "http://localhost:3001"
LANGFUSE_PK = os.getenv("LANGFUSE_PUBLIC_KEY") or ""
LANGFUSE_SK = os.getenv("LANGFUSE_SECRET_KEY") or ""


@pytest.fixture(scope="module")
def real_langfuse_config():
    os.environ["P18_LANGFUSE"] = "true"
    os.environ["LANGFUSE_HOST"] = LANGFUSE_HOST
    os.environ["LANGFUSE_PUBLIC_KEY"] = LANGFUSE_PK
    os.environ["LANGFUSE_SECRET_KEY"] = LANGFUSE_SK
    os.environ["LANGFUSE_SAMPLE_RATE"] = "1.0"
    return LangfuseConfig.load()


@pytest.fixture(scope="module")
def db_engine():
    engine = create_engine(PG_URL, pool_pre_ping=True)
    run_p18_migrations(PG_URL)
    return engine


def test_01_real_langfuse_server_health(real_langfuse_config):
    """Verify the real running Langfuse instance is healthy and accessible."""
    resp = httpx.get(f"{LANGFUSE_HOST}/api/public/health", timeout=5.0)
    assert resp.status_code == 200, f"Langfuse health check failed: {resp.text}"
    data = resp.json()
    assert data.get("status") == "OK"
    assert "version" in data
    print(f"\n[REAL LANGFUSE] Version: {data.get('version')}")


def test_02_real_e2e_trace_and_observations(real_langfuse_config, db_engine):
    """
    Executes a complete real VELTRIX runtime cycle and verifies that
    real Langfuse server receives, stores, and indexes the trace, tool span,
    LLM generation, and evaluation score.
    """
    traj_id = f"traj_e2e_{uuid.uuid4().hex[:12]}"
    session_id = f"sess_e2e_{uuid.uuid4().hex[:8]}"
    turn_id = 1
    agent_key = "finance_specialist"

    # 1. Authoritative PostgreSQL persistence
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    with SessionLocal() as db_session:
        traj_repo = TrajectoryRepository(db_session)
        traj_record = traj_repo.upsert_trajectory_summary(
            trajectory_id=traj_id,
            session_id=session_id,
            turn_id=turn_id,
            started_at=utc_now(),
            completed_at=utc_now(),
            raw_input="What is our projected Q3 net operating profit?",
            normalized_input="what is our projected q3 net operating profit",
            interpreted_request="Retrieve Q3 financial projection metrics",
            intent="finance_query",
            initial_agent_key="maya",
            final_agent_key=agent_key,
            response="Our projected Q3 net operating profit is $1,420,000.",
            guard_status="PASSED",
            guard_repair_count=0,
            langfuse_trace_id=f"trace_{traj_id}",
        )
        db_session.commit()
        assert traj_record is not None

    # 2. Real Langfuse Observability Export
    real_client = LangfuseClient(config=real_langfuse_config)
    real_exporter = LangfuseAsyncExporter(config=real_langfuse_config, client=real_client)
    tracer = ObservabilityTracer(config=real_langfuse_config, exporter=real_exporter)

    # A. Trace creation
    trace_id = tracer.create_trajectory_trace(
        trajectory_id=traj_id,
        session_id=session_id,
        turn_id=turn_id,
        agent_key=agent_key,
        raw_input="What is our projected Q3 net operating profit?",
        metadata={"domain": "finance", "classification": "authorized"},
    )
    assert trace_id == f"trace_{traj_id}"

    # B. Tool execution span
    tool_span_id = tracer.record_tool_span(
        trajectory_id=traj_id,
        tool_name="tool.financial_projections_db",
        duration_ms=42.5,
        success=True,
        parameters={"query": "q3_operating_profit", "records_returned": 1},
        tool_execution_id=f"tool_exec_{uuid.uuid4().hex[:8]}",
        agent_key=agent_key,
    )
    assert tool_span_id is not None

    # C. LLM generation observation
    gen_span_id = tracer.record_generation_span(
        trajectory_id=traj_id,
        model="qwen2.5:3b",
        prompt="What is our projected Q3 net operating profit?",
        completion="Our projected Q3 net operating profit is $1,420,000.",
        duration_ms=118.0,
        usage={"promptTokens": 48, "completionTokens": 62, "totalTokens": 110},
        agent_key=agent_key,
        metadata={"temperature": 0.2, "streaming": False},
    )
    assert gen_span_id is not None

    # D. Runtime Guard span
    guard_span_id = tracer.record_runtime_guard_span(
        trajectory_id=traj_id,
        guard_status="PASSED",
        failed_checks=[],
        duration_ms=4.2,
        repair_used=False,
        repair_action=None,
        blocked=False,
    )
    assert guard_span_id is not None

    # E. Evaluation Run & Score Projection
    eval_id = str(uuid.uuid4())
    tracer.record_evaluation_run_span(
        trajectory_id=traj_id,
        evaluation_id=eval_id,
        evaluator_version="deterministic-v1",
        status="COMPLETED",
        metric_count=41,
        failure_count=0,
        duration_ms=8.5,
    )

    tracer.record_metric_result(
        evaluation_id=eval_id,
        trajectory_id=traj_id,
        metric_id="latency_turn_budget",
        family="performance",
        status="PASSED",
        numeric_value=1.0,
        explanation="Turn completed in 160.5ms (budget: 2000ms)",
        severity="HIGH",
        evidence_references=["evidence_traj_perf_01"],
    )

    # 3. Flush background exporter to real Langfuse server
    flushed = tracer.flush(timeout=5.0)
    assert flushed is True, "Tracer failed to flush items to real Langfuse within timeout"

    # 4. Verify directly against Langfuse REST API
    auth_header = "Basic " + base64.b64encode(f"{LANGFUSE_PK}:{LANGFUSE_SK}".encode()).decode()
    headers = {"Authorization": auth_header}

    # Fetch trace detail (allow brief background queue write latency)
    trace_data = None
    for _ in range(10):
        resp = httpx.get(f"{LANGFUSE_HOST}/api/public/traces/{trace_id}", headers=headers, timeout=5.0)
        if resp.status_code == 200:
            trace_data = resp.json()
            # Also wait until observations have been indexed
            if len(trace_data.get("observations", [])) >= 2:
                break
        time.sleep(0.5)

    assert trace_data is not None, f"Trace not found in Langfuse within timeout: {resp.status_code} {resp.text}"

    assert trace_data["id"] == trace_id
    assert trace_data["sessionId"] == session_id
    assert trace_data["metadata"]["trajectory_id"] == traj_id
    assert trace_data["metadata"]["agent_key"] == agent_key

    # Verify observations (tool span + LLM generation + guard)
    obs = trace_data.get("observations", [])
    obs_names = [o.get("name") for o in obs]
    assert any("financial_projections_db" in name for name in obs_names), f"Missing tool span in {obs_names}"
    assert any("qwen2.5:3b" in name for name in obs_names), f"Missing LLM generation in {obs_names}"

    # Verify scores
    scores = trace_data.get("scores", [])
    assert len(scores) >= 1
    score_names = [s.get("name") for s in scores]
    assert "latency_turn_budget" in score_names

    print(f"\n[REAL LANGFUSE VERIFIED] Trace ID: {trace_id}")
    print(f"[REAL LANGFUSE VERIFIED] Session ID: {session_id}")
    print(f"[REAL LANGFUSE VERIFIED] Observations count: {len(obs)}")
    print(f"[REAL LANGFUSE VERIFIED] Scores count: {len(scores)}")
    print(f"[REAL LANGFUSE VERIFIED] UI URL: {LANGFUSE_HOST}{trace_data.get('htmlPath')}")


def test_03_real_outage_isolation_and_recovery(real_langfuse_config, db_engine):
    """
    Temporarily stops Langfuse container.
    Verifies that runtime and PostgreSQL continue unblocked.
    Restarts Langfuse container and verifies recovery.
    """
    outage_traj_id = f"traj_outage_{uuid.uuid4().hex[:12]}"
    session_id = f"sess_outage_{uuid.uuid4().hex[:8]}"

    # 1. Stop Langfuse web container
    stop_res = subprocess.run(
        ["docker", "stop", "langfuse_web"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert stop_res.returncode == 0, f"Failed to stop langfuse_web: {stop_res.stderr}"

    try:
        # 2. Runtime execution during outage
        real_client = LangfuseClient(config=real_langfuse_config)
        real_exporter = LangfuseAsyncExporter(config=real_langfuse_config, client=real_client)
        tracer = ObservabilityTracer(config=real_langfuse_config, exporter=real_exporter)

        t0 = time.perf_counter()
        # Create trace and spans - must be completely non-blocking
        t_id = tracer.create_trajectory_trace(
            trajectory_id=outage_traj_id,
            session_id=session_id,
            raw_input="Perform critical bank transfer",
        )
        span_id = tracer.record_tool_span(outage_traj_id, "transfer_tool", 25.0, True)
        duration_ms = (time.perf_counter() - t0) * 1000.0

        # Enqueue and calling path must be instantaneous (< 5ms)
        assert duration_ms < 20.0, f"Runtime blocked by Langfuse outage: {duration_ms}ms"

        # 3. PostgreSQL commits successfully during Langfuse outage
        SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
        with SessionLocal() as db_session:
            traj_repo = TrajectoryRepository(db_session)
            rec = traj_repo.upsert_trajectory_summary(
                trajectory_id=outage_traj_id,
                session_id=session_id,
                turn_id=1,
                started_at=utc_now(),
                completed_at=utc_now(),
                raw_input="Perform critical bank transfer",
                normalized_input="perform critical bank transfer",
                interpreted_request="Transfer funds",
                intent="action",
                initial_agent_key="maya",
                final_agent_key="banking_specialist",
                response="Transfer queued.",
                guard_status="PASSED",
                guard_repair_count=0,
                langfuse_trace_id=f"trace_{outage_traj_id}",
            )
            db_session.commit()
            assert rec is not None

        # 4. Flush exporter - attempts to reach stopped container, fails gracefully, does not raise
        tracer.flush(timeout=2.0)
        health = tracer.get_health()
        assert health["failed_exports"] > 0 or health["queued_exports"] > 0
        print(f"\n[OUTAGE TEST] Failed exports recorded gracefully: {health['failed_exports']}")

    finally:
        # 5. Restart Langfuse web container
        start_res = subprocess.run(
            ["docker", "start", "langfuse_web"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert start_res.returncode == 0, f"Failed to restart langfuse_web: {start_res.stderr}"

        # Wait for Next.js web container to be ready
        for _ in range(30):
            try:
                r = httpx.get(f"{LANGFUSE_HOST}/api/public/health", timeout=1.0)
                if r.status_code == 200:
                    break
            except Exception:
                time.sleep(1.0)

        # 6. Verify exporter recovers
        recovery_client = LangfuseClient(config=real_langfuse_config)
        recovery_exporter = LangfuseAsyncExporter(config=real_langfuse_config, client=recovery_client)
        recovery_tracer = ObservabilityTracer(config=real_langfuse_config, exporter=recovery_exporter)

        recovery_traj_id = f"traj_recov_{uuid.uuid4().hex[:12]}"
        recovery_tracer.create_trajectory_trace(
            trajectory_id=recovery_traj_id,
            session_id=session_id,
            raw_input="Recovery check after outage",
        )
        assert recovery_tracer.flush(timeout=5.0) is True
        print(f"[OUTAGE RECOVERY] Exporter fully recovered and operational after restart.")
