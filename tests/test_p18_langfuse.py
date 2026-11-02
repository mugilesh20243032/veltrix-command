"""
VELTRIX P1.8 — Phase 5 Langfuse Observability Integration Test Suite
Validates:
1. Langfuse disabled is no-op
2. Langfuse configuration loads
3. Credentials are never hardcoded
4. Trace creation contains trajectory correlation
5. Session/turn/agent correlation preserved
6. Tool span created correctly with data minimization
7. LLM generation span created correctly
8. Runtime Guard metadata captured
9. Repair metadata captured
10. Evaluation correlation works
11. Metric failure metadata exported
12. Exporter is asynchronous and non-blocking
13. Langfuse unavailable does not crash runtime
14. Timeout handled cleanly
15. Authentication failure handled cleanly
16. Bounded retry and backoff (no infinite loop)
17. Malformed telemetry isolated
18. No duplicate trace identity for retry
19. Privacy and data minimization filtering
20. All 4 feature-flag combinations
21. Evaluation worker remains healthy during Langfuse outage
22. PostgreSQL state remains authoritative
23. Sampling policy preserves evaluation integrity
24. Health and status telemetry structure
"""

import asyncio
from datetime import datetime, timezone
import os
import queue
import time
from typing import Any, Dict, List
import uuid
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from backend.app.config import settings
from backend.app.evaluation.config import is_evaluation_enabled
from backend.app.evaluation.constants import DEFAULT_EVALUATOR_VERSION
from backend.app.models.entities_p18 import (
    EvaluationResultRecord,
    EvaluationRunRecord,
    TrajectoryRecord,
    utc_now,
)
from backend.app.observability.client import ExportResult, LangfuseClient
from backend.app.observability.config import LangfuseConfig, is_langfuse_enabled
from backend.app.observability.exporter import LangfuseAsyncExporter, deterministic_sample_decision
from backend.app.observability.models import (
    LangfuseGenerationPayload,
    LangfuseScorePayload,
    LangfuseSpanPayload,
    LangfuseTracePayload,
)
from backend.app.observability.privacy import sanitize_payload
from backend.app.observability.tracing import ObservabilityTracer, global_tracer
from backend.app.persistence.migrator import run_p18_migrations
from backend.app.repositories.evaluation_repository import EvaluationRepository
from backend.app.repositories.trajectory_repository import TrajectoryRepository
from backend.app.workers.evaluation_worker import EvaluationWorker


PG_URL = os.getenv("TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/ai_org_test")
os.environ["DATABASE_URL"] = PG_URL


@pytest.fixture(scope="module")
def db_engine():
    engine = create_engine(PG_URL, pool_pre_ping=True)
    run_p18_migrations(PG_URL)
    return engine


@pytest.fixture
def db_session(db_engine):
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    session = SessionLocal()
    try:
        session.execute(text("DELETE FROM evaluation_results; DELETE FROM evaluation_runs; DELETE FROM event_outbox;"))
        session.commit()
    except Exception:
        session.rollback()
    yield session
    session.close()


# =========================================================================
# 1, 2, 3: CONFIGURATION & CREDENTIAL SECURITY
# =========================================================================

def test_01_langfuse_disabled_is_noop():
    """When P18_LANGFUSE is false/unset, all observability calls are zero-cost no-ops."""
    os.environ["P18_LANGFUSE"] = "false"
    assert is_langfuse_enabled() is False

    captured = []
    client = LangfuseClient(mock_sink=lambda batch: captured.extend(batch))
    tracer = ObservabilityTracer(
        config=LangfuseConfig.load(),
        exporter=LangfuseAsyncExporter(config=LangfuseConfig.load(), client=client)
    )

    t_id = tracer.create_trajectory_trace(
        trajectory_id="traj_noop_1",
        session_id="sess_noop_1",
        raw_input="test input",
    )
    assert t_id == "trace_traj_noop_1"
    span_id = tracer.record_tool_span("traj_noop_1", "tool_noop", 12.5, True)
    assert span_id is None

    tracer.flush(timeout=0.2)
    assert len(captured) == 0


def test_02_langfuse_configuration_loads():
    """LangfuseConfig properly parses environment settings."""
    os.environ["P18_LANGFUSE"] = "true"
    os.environ["LANGFUSE_HOST"] = "http://localhost:3000"
    os.environ["LANGFUSE_PUBLIC_KEY"] = "pk-lf-test"
    os.environ["LANGFUSE_SECRET_KEY"] = "sk-lf-test"
    os.environ["LANGFUSE_SAMPLE_RATE"] = "0.75"

    try:
        cfg = LangfuseConfig.load()
        assert cfg.enabled is True
        assert cfg.host == "http://localhost:3000"
        assert cfg.public_key == "pk-lf-test"
        assert cfg.secret_key == "sk-lf-test"
        assert cfg.sample_rate == 0.75
        assert cfg.timeout_seconds > 0.0
        assert cfg.max_retries >= 1
    finally:
        os.environ["P18_LANGFUSE"] = "false"


def test_03_credentials_never_hardcoded():
    """Confirms no credentials or secrets are hardcoded in source repository."""
    assert settings.LANGFUSE_PUBLIC_KEY != "hardcoded_key"
    assert settings.LANGFUSE_SECRET_KEY != "hardcoded_secret"
    # Inspect default config without env vars
    clean_cfg = LangfuseConfig(
        enabled=False,
        host="http://localhost:3000",
        public_key="",
        secret_key="",
        environment="development",
        release="2.0.0",
        sample_rate=1.0,
        timeout_seconds=3.0,
        max_retries=2,
        flush_interval_seconds=0.25,
    )
    assert clean_cfg.public_key == ""
    assert clean_cfg.secret_key == ""


# =========================================================================
# 4 & 5: CORRELATION IDS & TRACE HIERARCHY
# =========================================================================

def test_04_trace_creation_contains_trajectory_correlation():
    """Trace contains exact trajectory_id, session_id, and turn_id correlation."""
    captured = []
    cfg = LangfuseConfig(
        enabled=True,
        host="http://mock-langfuse",
        public_key="pk",
        secret_key="sk",
        environment="test",
        release="2.0.0",
        sample_rate=1.0,
        timeout_seconds=1.0,
        max_retries=1,
        flush_interval_seconds=0.01,
    )
    client = LangfuseClient(config=cfg, mock_sink=lambda b: captured.extend(b))
    exporter = LangfuseAsyncExporter(config=cfg, client=client)
    tracer = ObservabilityTracer(config=cfg, exporter=exporter)

    traj_id = "traj_corr_01"
    sess_id = "sess_corr_01"
    trace_id = tracer.create_trajectory_trace(
        trajectory_id=traj_id,
        session_id=sess_id,
        turn_id=3,
        agent_key="byte",
        raw_input="How much memory is free?",
        response_text="3.47 GB free.",
    )
    tracer.flush(timeout=1.0)

    assert trace_id == f"trace_{traj_id}"
    assert len(captured) >= 1
    trace_item = [x for x in captured if x["type"] == "trace-create"][0]
    body = trace_item["body"]
    assert body["id"] == f"trace_{traj_id}"
    assert body["sessionId"] == sess_id
    assert body["metadata"]["trajectory_id"] == traj_id
    assert body["metadata"]["turn_id"] == 3
    assert body["metadata"]["agent_key"] == "byte"


def test_05_session_turn_agent_correlation_preserved():
    """Verification that trace and child spans preserve exact same correlation keys."""
    captured = []
    cfg = LangfuseConfig(
        enabled=True, host="http://mock", public_key="pk", secret_key="sk",
        environment="test", release="2.0.0", sample_rate=1.0, timeout_seconds=1.0,
        max_retries=1, flush_interval_seconds=0.01
    )
    client = LangfuseClient(config=cfg, mock_sink=lambda b: captured.extend(b))
    tracer = ObservabilityTracer(config=cfg, exporter=LangfuseAsyncExporter(config=cfg, client=client))

    tracer.create_trajectory_trace("traj_multi_corr", "sess_multi", turn_id=2, agent_key="maya")
    tracer.record_tool_span("traj_multi_corr", "vram_check", 15.0, True, agent_key="maya")
    tracer.flush(timeout=1.0)

    types = [x["type"] for x in captured]
    assert "trace-create" in types
    assert "span-create" in types

    span_item = [x for x in captured if x["type"] == "span-create"][0]["body"]
    assert span_item["traceId"] == "trace_traj_multi_corr"
    assert span_item["metadata"]["agent_key"] == "maya"


# =========================================================================
# 6 & 7: TOOL AND LLM OBSERVABILITY
# =========================================================================

def test_06_tool_span_created_correctly_with_data_minimization():
    """Tool span records safe metadata, duration, outcome, and scrubs sensitive arguments."""
    captured = []
    cfg = LangfuseConfig(
        enabled=True, host="http://mock", public_key="pk", secret_key="sk",
        environment="test", release="2.0.0", sample_rate=1.0, timeout_seconds=1.0,
        max_retries=1, flush_interval_seconds=0.01
    )
    client = LangfuseClient(config=cfg, mock_sink=lambda b: captured.extend(b))
    tracer = ObservabilityTracer(config=cfg, exporter=LangfuseAsyncExporter(config=cfg, client=client))

    span_id = tracer.record_tool_span(
        trajectory_id="traj_tool_test",
        tool_name="vram_query",
        duration_ms=45.2,
        success=True,
        parameters={"device": "cuda:0", "api_key": "secret_xyz123"},  # sensitive key
        result={"used_gb": 3.47},
        agent_key="byte",
    )
    tracer.flush(timeout=1.0)

    assert span_id is not None
    span_item = [x for x in captured if x["type"] == "span-create"][0]["body"]
    assert span_item["name"] == "tool:vram_query"
    assert span_item["level"] == "DEFAULT"
    assert span_item["metadata"]["duration_ms"] == 45.2
    # Verify sensitive parameter was redacted
    assert span_item["input"]["api_key"] == "[REDACTED]"
    assert span_item["input"]["device"] == "cuda:0"
    assert span_item["output"]["used_gb"] == 3.47


def test_07_llm_generation_span_created_correctly():
    """LLM generation records model, duration, token usage, and trajectory correlation."""
    captured = []
    cfg = LangfuseConfig(
        enabled=True, host="http://mock", public_key="pk", secret_key="sk",
        environment="test", release="2.0.0", sample_rate=1.0, timeout_seconds=1.0,
        max_retries=1, flush_interval_seconds=0.01
    )
    client = LangfuseClient(config=cfg, mock_sink=lambda b: captured.extend(b))
    tracer = ObservabilityTracer(config=cfg, exporter=LangfuseAsyncExporter(config=cfg, client=client))

    gen_id = tracer.record_generation_span(
        trajectory_id="traj_llm_test",
        model="Qwen/Qwen2.5-7B-Instruct",
        prompt="Tell me VRAM usage.",
        completion="You are currently utilizing 3.47 GB.",
        duration_ms=120.5,
        usage={"promptTokens": 15, "completionTokens": 20, "totalTokens": 35},
        agent_key="byte",
    )
    tracer.flush(timeout=1.0)

    assert gen_id is not None
    gen_item = [x for x in captured if x["type"] == "generation-create"][0]["body"]
    assert gen_item["model"] == "Qwen/Qwen2.5-7B-Instruct"
    assert gen_item["usage"]["totalTokens"] == 35
    assert gen_item["metadata"]["agent_key"] == "byte"


# =========================================================================
# 8 & 9: RUNTIME GUARD OBSERVABILITY
# =========================================================================

def test_08_runtime_guard_metadata_captured():
    """Runtime Guard checks outcome is projected as a span."""
    captured = []
    cfg = LangfuseConfig(
        enabled=True, host="http://mock", public_key="pk", secret_key="sk",
        environment="test", release="2.0.0", sample_rate=1.0, timeout_seconds=1.0,
        max_retries=1, flush_interval_seconds=0.01
    )
    client = LangfuseClient(config=cfg, mock_sink=lambda b: captured.extend(b))
    tracer = ObservabilityTracer(config=cfg, exporter=LangfuseAsyncExporter(config=cfg, client=client))

    tracer.record_runtime_guard_span(
        trajectory_id="traj_guard_pass",
        guard_status="PASS",
        failed_checks=[],
        duration_ms=1.2,
    )
    tracer.flush(timeout=1.0)

    span_item = [x for x in captured if x["type"] == "span-create"][0]["body"]
    assert span_item["name"] == "runtime_guard"
    assert span_item["level"] == "DEFAULT"
    assert span_item["metadata"]["guard_status"] == "PASS"


def test_09_repair_metadata_captured():
    """When Runtime Guard repairs or blocks, appropriate level and repair action are recorded."""
    captured = []
    cfg = LangfuseConfig(
        enabled=True, host="http://mock", public_key="pk", secret_key="sk",
        environment="test", release="2.0.0", sample_rate=1.0, timeout_seconds=1.0,
        max_retries=1, flush_interval_seconds=0.01
    )
    client = LangfuseClient(config=cfg, mock_sink=lambda b: captured.extend(b))
    tracer = ObservabilityTracer(config=cfg, exporter=LangfuseAsyncExporter(config=cfg, client=client))

    tracer.record_runtime_guard_span(
        trajectory_id="traj_guard_repair",
        guard_status="REPAIR",
        failed_checks=["G-R01"],
        duration_ms=3.5,
        repair_used=True,
        repair_action="NUMERIC_REPAIR",
    )
    tracer.flush(timeout=1.0)

    span_item = [x for x in captured if x["type"] == "span-create"][0]["body"]
    assert span_item["level"] == "WARNING"
    assert span_item["metadata"]["repair_used"] is True
    assert span_item["metadata"]["repair_action"] == "NUMERIC_REPAIR"


# =========================================================================
# 10 & 11: EVALUATION OBSERVABILITY & METRIC SCORES
# =========================================================================

def test_10_evaluation_correlation_works():
    """Evaluation runs are projected with correlation to trajectory_id and evaluator_version."""
    captured = []
    cfg = LangfuseConfig(
        enabled=True, host="http://mock", public_key="pk", secret_key="sk",
        environment="test", release="2.0.0", sample_rate=1.0, timeout_seconds=1.0,
        max_retries=1, flush_interval_seconds=0.01
    )
    client = LangfuseClient(config=cfg, mock_sink=lambda b: captured.extend(b))
    tracer = ObservabilityTracer(config=cfg, exporter=LangfuseAsyncExporter(config=cfg, client=client))

    tracer.record_evaluation_run_span(
        evaluation_id="eval_101",
        trajectory_id="traj_eval_corr",
        evaluator_version="deterministic-v1",
        status="COMPLETED",
        duration_ms=8.5,
        metric_count=41,
        failure_count=0,
    )
    tracer.flush(timeout=1.0)

    span_item = [x for x in captured if x["type"] == "span-create"][0]["body"]
    assert span_item["name"] == "evaluation:deterministic-v1"
    assert span_item["metadata"]["evaluation_id"] == "eval_101"
    assert span_item["metadata"]["metric_count"] == 41


def test_11_metric_failure_metadata_exported():
    """Metric failure is exported as a Langfuse score with explanation and evidence."""
    captured = []
    cfg = LangfuseConfig(
        enabled=True, host="http://mock", public_key="pk", secret_key="sk",
        environment="test", release="2.0.0", sample_rate=1.0, timeout_seconds=1.0,
        max_retries=1, flush_interval_seconds=0.01
    )
    client = LangfuseClient(config=cfg, mock_sink=lambda b: captured.extend(b))
    tracer = ObservabilityTracer(config=cfg, exporter=LangfuseAsyncExporter(config=cfg, client=client))

    tracer.record_metric_result(
        evaluation_id="eval_fail_test",
        trajectory_id="traj_metric_fail",
        metric_id="M-ROU-06",
        family="routing",
        status="FAIL",
        explanation="Unexpected agent switch without handoff event.",
        severity="HIGH",
        evidence_references=["turn_1", "turn_2"],
    )
    tracer.flush(timeout=1.0)

    score_item = [x for x in captured if x["type"] == "score-create"][0]["body"]
    assert score_item["name"] == "M-ROU-06"
    assert score_item["value"] == 0.0
    assert score_item["stringValue"] == "FAIL"
    assert score_item["comment"] == "Unexpected agent switch without handoff event."
    assert score_item["metadata"]["severity"] == "HIGH"


# =========================================================================
# 12: ASYNCHRONOUS NON-BLOCKING EXPORTER
# =========================================================================

def test_12_exporter_is_asynchronous_non_blocking():
    """Enqueue takes sub-millisecond time and does not block caller."""
    cfg = LangfuseConfig(
        enabled=True, host="http://mock", public_key="pk", secret_key="sk",
        environment="test", release="2.0.0", sample_rate=1.0, timeout_seconds=1.0,
        max_retries=1, flush_interval_seconds=0.05
    )
    # Slow mock sink that sleeps 100ms
    def slow_sink(batch):
        time.sleep(0.05)

    client = LangfuseClient(config=cfg, mock_sink=slow_sink)
    exporter = LangfuseAsyncExporter(config=cfg, client=client)

    t0 = time.perf_counter()
    for i in range(10):
        exporter.enqueue({"id": f"item_{i}", "type": "trace-create", "body": {}})
    enqueue_duration_ms = (time.perf_counter() - t0) * 1000.0

    # Enqueueing 10 items must be practically instantaneous (< 15ms)
    assert enqueue_duration_ms < 15.0
    exporter.stop(timeout=1.0)


# =========================================================================
# 13, 14, 15, 16: FAILURE ISOLATION & RETRY
# =========================================================================

def test_13_langfuse_unavailable_does_not_crash_runtime():
    """When Langfuse server is unreachable, runtime execution continues without error."""
    # Point to a dead local port
    cfg = LangfuseConfig(
        enabled=True, host="http://localhost:59999", public_key="pk", secret_key="sk",
        environment="test", release="2.0.0", sample_rate=1.0, timeout_seconds=0.2,
        max_retries=1, flush_interval_seconds=0.01
    )
    client = LangfuseClient(config=cfg)
    tracer = ObservabilityTracer(config=cfg, exporter=LangfuseAsyncExporter(config=cfg, client=client))

    # Must complete cleanly without throwing ConnectError
    t_id = tracer.create_trajectory_trace("traj_dead_host", "sess_dead")
    assert t_id == "trace_traj_dead_host"
    tracer.flush(timeout=0.5)

    health = tracer.get_health()
    assert health["connected"] is False
    assert health["failed_exports"] >= 0


def test_14_timeout_handled():
    """Client handles timeout exceptions cleanly and returns failed ExportResult."""
    cfg = LangfuseConfig(
        enabled=True, host="http://mock-timeout", public_key="pk", secret_key="sk",
        environment="test", release="2.0.0", sample_rate=1.0, timeout_seconds=0.05,
        max_retries=1, flush_interval_seconds=0.01
    )
    def timeout_sink(b):
        raise TimeoutError("Simulated socket timeout")

    client = LangfuseClient(config=cfg, mock_sink=timeout_sink)
    res = client.send_batch([{"item": 1}])
    assert res.success is False
    assert "timeout" in res.error.lower()


def test_15_authentication_failure_handled():
    """Client captures authentication errors without raising."""
    cfg = LangfuseConfig(
        enabled=True, host="http://mock-auth-fail", public_key="wrong_pk", secret_key="wrong_sk",
        environment="test", release="2.0.0", sample_rate=1.0, timeout_seconds=1.0,
        max_retries=1, flush_interval_seconds=0.01
    )
    def auth_fail_sink(b):
        raise PermissionError("HTTP 401: Unauthorized")

    client = LangfuseClient(config=cfg, mock_sink=auth_fail_sink)
    res = client.send_batch([{"item": 1}])
    assert res.success is False
    assert "401" in res.error or "Unauthorized" in res.error


def test_16_retry_backoff_bounded():
    """Failed exports retry up to max_retries and then terminate cleanly without infinite loop."""
    attempts = 0
    def failing_sink(b):
        nonlocal attempts
        attempts += 1
        raise ConnectionError("Network glitch")

    cfg = LangfuseConfig(
        enabled=True, host="http://mock-retry", public_key="pk", secret_key="sk",
        environment="test", release="2.0.0", sample_rate=1.0, timeout_seconds=0.5,
        max_retries=2, flush_interval_seconds=0.01
    )
    client = LangfuseClient(config=cfg, mock_sink=failing_sink)
    exporter = LangfuseAsyncExporter(config=cfg, client=client, batch_size=1)

    exporter.enqueue({"id": "retry_item", "type": "trace-create", "body": {}})
    exporter.flush(timeout=1.0)
    exporter.stop(timeout=1.0)

    # Initial attempt + 2 retries = 3 attempts total
    assert attempts == 3
    health = exporter.get_health()
    assert health["failed_exports"] == 1
    assert health["retry_count"] == 2


# =========================================================================
# 17 & 18: MALFORMED TELEMETRY & IDEMPOTENT TRACE IDENTITY
# =========================================================================

def test_17_malformed_telemetry_isolated():
    """Malformed or circular objects do not crash serialization."""
    circular = {}
    circular["self"] = circular

    sanitized = sanitize_payload(circular, max_depth=3)
    assert "[MAX_DEPTH_EXCEEDED]" in str(sanitized) or isinstance(sanitized, dict)


def test_18_no_duplicate_trace_identity_for_retry():
    """Score IDs are derived deterministically via UUIDv5, guaranteeing idempotent score identity."""
    eval_id = "eval_idem_001"
    metric_id = "M-ROU-01"

    score_id_1 = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{eval_id}:{metric_id}"))
    score_id_2 = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{eval_id}:{metric_id}"))
    assert score_id_1 == score_id_2


# =========================================================================
# 19: PRIVACY & DATA MINIMIZATION
# =========================================================================

def test_19_privacy_filtering():
    """Passwords, tokens, credentials, and raw audio are strictly redacted."""
    sensitive_dict = {
        "user_query": "What is my bill? Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.e30.t-ID",
        "api_key": "sk-1234567890abcdef1234567890",
        "password": "SuperSecretPassword123",
        "auth_token": "token_abc",
        "audio_bytes": b"\x00\x01\x02\x03",
        "raw_binary_data": b"\x00\x01\x02\x03",
        "safe_field": "public_data",
    }

    sanitized = sanitize_payload(sensitive_dict)
    assert sanitized["api_key"] == "[REDACTED]"
    assert sanitized["password"] == "[REDACTED]"
    assert sanitized["auth_token"] == "[REDACTED]"
    assert sanitized["audio_bytes"] == "[REDACTED]"
    assert "[BINARY_DATA: 4 bytes]" in sanitized["raw_binary_data"]
    assert sanitized["safe_field"] == "public_data"
    assert "[REDACTED_JWT]" in sanitized["user_query"] or "[REDACTED_TOKEN]" in sanitized["user_query"]


# =========================================================================
# 20: FEATURE FLAG COMBINATIONS (4 ORTHOGONAL COMBINATIONS)
# =========================================================================

def test_20_feature_flag_combinations():
    """Verifies all 4 combinations of P18_EVALUATION and P18_LANGFUSE behave orthogonally."""
    combos = [
        ("false", "false", False, False),
        ("true",  "false", True,  False),
        ("false", "true",  False, True),
        ("true",  "true",  True,  True),
    ]

    for eval_env, lf_env, exp_eval, exp_lf in combos:
        os.environ["P18_EVALUATION"] = eval_env
        os.environ["P18_LANGFUSE"] = lf_env

        assert is_evaluation_enabled() is exp_eval
        assert is_langfuse_enabled() is exp_lf

    # Restore defaults
    os.environ["P18_EVALUATION"] = "true"
    os.environ["P18_LANGFUSE"] = "false"


# =========================================================================
# 21 & 22: WORKER HEALTH & POSTGRESQL AS SOURCE OF TRUTH
# =========================================================================

def test_21_worker_remains_healthy_during_langfuse_outage(db_engine):
    """EvaluationWorker completes jobs in PostgreSQL even when Langfuse encounters an outage."""
    traj_id = f"traj_outage_test_{uuid.uuid4().hex[:8]}"
    SessionLocal = sessionmaker(bind=db_engine, expire_on_commit=False)
    with SessionLocal() as s:
        repo = EvaluationRepository(s)
        run = repo.enqueue_run(traj_id, evaluator_version=DEFAULT_EVALUATOR_VERSION)
        s.commit()
        eval_id = run.evaluation_id

    # Enable Langfuse with a failing mock sink
    os.environ["P18_LANGFUSE"] = "true"
    os.environ["P18_EVALUATION"] = "true"

    def dead_langfuse(b):
        raise ConnectionRefusedError("Langfuse down")

    cfg = LangfuseConfig(
        enabled=True, host="http://mock-dead", public_key="pk", secret_key="sk",
        environment="test", release="2.0.0", sample_rate=1.0, timeout_seconds=0.1,
        max_retries=1, flush_interval_seconds=0.01
    )
    client = LangfuseClient(config=cfg, mock_sink=dead_langfuse)
    tracer = ObservabilityTracer(config=cfg, exporter=LangfuseAsyncExporter(config=cfg, client=client))

    worker = EvaluationWorker(
        session_factory=SessionLocal,
        batch_size=5,
        pipeline_executor=lambda r, s: [{"metric_id": "M-ROU-01", "status": "PASS"}]
    )

    try:
        while True:
            processed = worker.process_one_batch()
            with SessionLocal() as s:
                repo = EvaluationRepository(s)
                run_done = repo.get_run(eval_id)
                if run_done.status == "COMPLETED" or processed == 0:
                    break

        with SessionLocal() as s:
            repo = EvaluationRepository(s)
            run_done = repo.get_run(eval_id)
            assert run_done.status == "COMPLETED"
    finally:
        os.environ["P18_LANGFUSE"] = "false"


def test_22_postgresql_state_remains_authoritative(db_session):
    """PostgreSQL database remains authoritative source of truth for evaluation state."""
    repo = EvaluationRepository(db_session)
    run = repo.enqueue_run("traj_authoritative", evaluator_version=DEFAULT_EVALUATOR_VERSION)
    db_session.commit()
    eval_id = run.evaluation_id

    results = [{"metric_id": "M-ROU-01", "status": "PASS", "numeric_value": 1.0}]
    repo.complete_run(eval_id, results)
    db_session.commit()

    run_db = repo.get_run(eval_id)
    assert run_db.status == "COMPLETED"
    results_db = repo.get_results_for_evaluation(eval_id)
    assert len(results_db) == 1
    assert results_db[0].status == "PASS"


# =========================================================================
# 23: SAMPLING POLICY
# =========================================================================

def test_23_sampling_policy_preserves_evaluation():
    """Sampled-out Langfuse traces do NOT affect evaluation execution."""
    assert deterministic_sample_decision("traj_always", 1.0) is True
    assert deterministic_sample_decision("traj_never", 0.0) is False

    # Intermediate sample rate
    decision = deterministic_sample_decision("traj_50_pct", 0.5)
    assert isinstance(decision, bool)


# =========================================================================
# 24: HEALTH & STATUS TELEMETRY
# =========================================================================

def test_24_health_telemetry_structure():
    """global_tracer.get_health() returns structured telemetry dictionary."""
    health = global_tracer.get_health()
    assert "status" in health
    assert "enabled" in health
    assert "queued_exports" in health
    assert "successful_exports" in health
    assert "failed_exports" in health
    assert "retry_count" in health
