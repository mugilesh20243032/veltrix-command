# MIGRATION PLAN — Autonomous AI Organization

This document defines the 16-phase progressive migration plan to evolve the existing repository into the Autonomous AI Organization.

---

## Migration Roadmap Overview

```
CURRENT CODEBASE (Prototype)
  │
  ├─► Phase 0: Audit & Architecture Documentation (Completed)
  ├─► Phase 1: Foundation (Docker Compose + PostgreSQL + FastAPI Core Framework)
  ├─► Phase 2: Local GPU LLM Provider (OpenAI-compatible HTTP Interface + Hardware Telemetry)
  ├─► Phase 3: Declarative Agent Definition System (YAML Loader + AgentRegistry + AgentRuntime)
  ├─► Phase 4: Core Operational Agents (Maya Central Companion, Atlas Monitoring, Phoenix Recovery)
  ├─► Phase 5: Task Management Engine (PostgreSQL Persistent Tasks + Priority + Background Workers)
  ├─► Phase 6: Pub/Sub Event System (EventBus + Typed Events)
  ├─► Phase 7: Atlas Real-Time Health & Performance Monitoring
  ├─► Phase 8: Phoenix Autonomous Diagnostic & Multi-Strategy Recovery Engine
  ├─► Phase 9: Multi-Tier Persistent Memory System (PostgreSQL + Qdrant Embeddings)
  ├─► Phase 10: Voice Engine (Faster-Whisper STT + Kokoro TTS + Web Console)
  ├─► Phase 11: Expand to Full 35+ Specialized Domain Agent Roster
  ├─► Phase 12: World Intelligence Gathering & Source Tracking
  ├─► Phase 13: Scheduled Workflows (Daily Briefing + Weekly AI Council Deliberation)
  ├─► Phase 14: System Observability & OpenTelemetry Metrics
  ├─► Phase 15: Security Boundaries, Tool Permissions & Execution Sandboxing
  └─► Phase 16: Production Hardening, Verification Suite & Failure Simulation
```

---

## Detailed Phase Breakdown

### Phase 0 — Audit & Planning (COMPLETED)
- Inspect existing files, dependencies, hardware, Docker setup, and database.
- Produce `docs/CODEBASE_AUDIT.md`, `docs/ARCHITECTURE.md`, and `docs/MIGRATION_PLAN.md`.

### Phase 1 — Foundation & Core Backend Refactor
- Refactor `docker-compose.yml` to launch `postgres`, `qdrant`, `redis`, `llm_server` (optional local wrapper), and `backend`.
- Create clean FastAPI application layout under `backend/app/`:
  `api/`, `agents/`, `tasks/`, `events/`, `memory/`, `monitoring/`, `recovery/`, `services/`, `models/`, `config/`.
- Implement PostgreSQL models using SQLModel/SQLAlchemy (`users`, `agents`, `tasks`, `events`, `agent_memory`, `meetings`, `reports`).

### Phase 2 — LLM Provider Layer
- Implement `LLMProvider` interface with `LocalGPUProvider` targeting local GPU inference (vLLM / llama-cpp HTTP server / Ollama API).
- Implement streaming support and real-time hardware telemetry (`GPU`, `VRAM`, `CPU`, `RAM`).

### Phase 3 — Agent Runtime & Registry
- Create YAML declarative parser under `backend/app/agents/declarative/`.
- Create `AgentRegistry` to load, search, and manage agent status.
- Implement reusable `AgentRuntime` supporting memory injection, tool calls, and event generation.

### Phase 4 — Core Operational Agents
- Implement Maya (Central Companion) for request routing and user interaction.
- Implement Atlas (Operations Monitoring) stub and Phoenix (Recovery Engineer) stub.
- Implement core domain specialists: Aria (AI Research), Arjun (Backend), Testy (QA), Architect (System Architecture).

### Phase 5 — Persistent Task System
- Implement background task queues with status transitions (`CREATED`, `QUEUED`, `ASSIGNED`, `IN_PROGRESS`, `BLOCKED`, `FAILED`, `RECOVERING`, `COMPLETED`).
- Support task dependencies and parent/child task workflows.

### Phase 6 — Event-Driven Architecture
- Implement in-memory / Redis `EventBus` with async pub/sub.
- Emit events for all state changes (`agent.*`, `task.*`, `tool.*`, `recovery.*`).

### Phase 7 — Atlas Operations Monitoring
- Implement active health checks and metric tracking across agents, workers, tasks, and system hardware.

### Phase 8 — Phoenix Failure Recovery Engine
- Implement multi-strategy recovery engine (Retry -> Reset Context -> Re-prompt -> Reassign -> Restart Agent -> Human Escalation).

### Phase 9 — Multi-Tier Memory
- Integrate PostgreSQL structured persistence with Qdrant vector storage for short-term, agent-specific, project, and organizational memory.

### Phase 10 — Voice Engine & Interactive Console
- Integrate STT (Faster-Whisper CUDA) and TTS (Kokoro) into streaming API handlers.

### Phase 11 — Expand to 35+ Agents
- Create YAML definitions for all 35+ specialized agents across Operations, World Intelligence, Business, AI/Tech, Engineering, Knowledge, Creative, and Meta Intelligence departments.

### Phase 12 — World Intelligence & Verification
- Integrate web search and web scraper tools with source verification (tracking URL, publisher, date, confidence, source type).

### Phase 13 — Scheduled Workflows & Weekly AI Council
- Implement cron-like scheduler for morning briefings, news scans, and weekly multi-agent AI Council meetings with auto-generated reports.

### Phase 14 — Observability
- Add structured JSON logs, tracing, metric endpoints, and GPU/VRAM telemetry.

### Phase 15 — Security & Sandboxing
- Implement Level 0-4 autonomy boundaries, tool permission checks, and safe command execution sandboxing.

### Phase 16 — Verification & Hardening
- Implement comprehensive automated test suites (unit, integration, recovery simulation tests) ensuring zero fake functionality.
