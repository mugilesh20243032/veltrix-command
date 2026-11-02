# ARCHITECTURE & TECHNICAL CONTEXT — SYNAPSE AI CORPORATION

**System Name:** SYNAPSE AI CORPORATION (Autonomous AI Organization)  
**Architecture Pattern:** Modular Micro-Kernel + Event-Driven Multi-Agent Runtime  
**Deployment Model:** Containerized Local Stack (Docker Compose with CUDA GPU Support)  
**Last Updated:** August 18, 2026  

---

## 1. System Overview

SYNAPSE AI CORPORATION is a continuously running 24/7 autonomous ecosystem powered by 38 specialized AI agents operating under a central companion (**Maya**), supervised by an Operations Monitoring Agent (**Atlas**), auto-repaired by a Failure Recovery Agent (**Phoenix**), and monitored via real-time hardware telemetry.

### Repository Coexistence (Dual Architecture Note)
The repository currently contains two architectural generations:
1. **Legacy Prototype Core (`/agents`, `/graph`, `/modules`, `/main.py`):** Single-session CLI voice automation prototype built with LangGraph, Playwright, Faster-Whisper, and Qdrant.
2. **Target Enterprise Stack (`/backend/app`, `/agent-definitions`, `/frontend`):** Continuous 24/7 FastAPI event-driven backend, 38 YAML declarative agent specifications, React SPA dashboard, real-time WebSocket telemetry, background scheduler, and Phoenix recovery engine.

```
+-----------------------------------------------------------------------------------+
|                                 USER INTERFACE                                    |
|   Web Console (React 18) | Telemetry | 38-Agent Matrix | Task Queue | Council     |
+------------------------------------------+----------------------------------------+
                                           | WebSockets (/ws/telemetry) & REST API (/api)
+------------------------------------------v----------------------------------------+
|                               FASTAPI BACKEND SERVICE                             |
|  +--------------------+  +-------------------+  +-------------------------------+ |
|  | Agentic Engine     |  | Task Manager      |  | Event Bus (In-Memory / Redis) | |
|  +--------------------+  +-------------------+  +-------------------------------+ |
+------------------------------------------+----------------------------------------+
                                           | Pub/Sub & Agent Runtime
+------------------------------------------v----------------------------------------+
|                                AGENT RUNTIME CORE                                 |
|  +----------------------+   +-----------------------+   +----------------------+  |
|  | Maya (Central AI)    |   | Atlas (Monitoring)    |   | Phoenix (Recovery)   |  |
|  +----------------------+   +-----------------------+   +----------------------+  |
|  | 35+ Specialized Domain Agents (Dev, Warren, Shield, Sonic, Aria, Sentinel...)  |
|  +--------------------------------------------------------------------------------+  |
|  | Declarative Agent Definition Loader (YAML -> SQLModel DB)                      |
|  +--------------------------------------------------------------------------------+  |
|  | Tool Executor & CommandSandbox (Security Jails & AST Code Blockers)            |
+------------------------------------------+----------------------------------------+
                                           | DB & Inference Interfaces
+--------------------+   +-----------------+---+   +--------------------------------+
| Local GPU LLM API  |   | PostgreSQL / SQLite |   | Qdrant Vector Memory           |
| (Ollama / vLLM)    |   | (Tasks, Events,     |   | (Agent Memories, Multi-Tier    |
| CUDA RTX 3050      |   |  Agent State, Logs) |   |  Vector Storage)               |
+--------------------+   +---------------------+   +--------------------------------+
```

---

## 2. Technology Stack

### Frontend
- **Framework:** React 18 (CDN / Babel Standalone script execution)
- **Styling:** Custom Modern Dark Glassmorphism CSS (`index.css`)
- **Real-Time Communication:** WebSockets (`ws://localhost:8000/ws/telemetry`)
- **Speech Synthesis:** Browser SpeechSynthesis API with gender/pitch matching (`AGENT_VOICE_PROFILES`)

### Backend
- **Framework:** FastAPI, Uvicorn, Asyncio
- **Database / ORM:** SQLModel (SQLAlchemy) with SQLite (`ai_org.db`) for local dev & PostgreSQL 16 for Docker stack
- **Vector DB:** Qdrant
- **Event Engine & Scheduling:** Custom `EventBus` (Pub/Sub) + `BackgroundSchedulerEngine`
- **Security:** AST Python analysis & `CommandSandbox` (Path jail containment, autonomy level checks)

### AI / LLM Architecture
- **Inference Engine:** `LocalGPUProvider` targeting OpenAI-compatible endpoints (`http://localhost:8080/v1` or Ollama `http://localhost:11434/v1`)
- **Hardware Telemetry:** `pynvml` (NVIDIA NVML) for VRAM/GPU temp & `psutil` for CPU/RAM telemetry
- **Fallback Execution:** Built-in domain fallback completion generator when local LLM server is unreachable

---

## 3. Declarative 38-Agent System

Agents are defined in YAML format in `agent-definitions/*.yaml`:
- **Central Coordinator:** Maya (`maya.yaml`)
- **Supervision & Recovery:** Atlas (`atlas.yaml`), Phoenix (`phoenix.yaml`)
- **Domain Specialists (35+):** 
  - *Engineering & Tech:* Dev, Arjun, Architect, Byte, Forge
  - *Creative & Media:* Sonic, Muse, Story, Pixel, Lens
  - *Finance & Strategy:* Warren, Finley, Ledger
  - *Security & Defense:* Shield, Cipher, Sage
  - *Intelligence & PR:* Nova, Siren, Sentinel
  - *AI Research:* Aria, Echo

The `AgentRegistry` dynamically parses these definitions at startup and synchronizes them into the SQLModel database (`agents` table).

---

## 4. End-to-End Request & Handoff Lifecycle

```
User Prompt (Console / Voice)
       |
       v
POST /api/conversations
       |
       v
AgenticEngine.classify_and_route()
  ├── 1. "RETURN_TO_MAYA" -> Re-connect to Maya
  ├── 2. "CLARIFICATION_NEEDED" -> Maya asks user clarifying question
  ├── 3. "HANDOFF" -> Hand off session to specialized subagent (e.g. Warren, Dev, Sonic)
  ├── 4. "SUBAGENT_EXECUTION" -> Execute prompt directly with connected subagent
  └── 5. "RECOMMENDATION" -> Maya provides advice & recommends agents
       |
       v
AgentRuntime.execute_task()
  ├── Check tool declarations in YAML definition
  ├── Execute tools via ToolExecutor
  ├── Query LocalGPUProvider (LLM / Fallback)
  └── Persist state to DB & emit Event to EventBus
       |
       v
WebSocket Broadcast -> UI updates Telemetry, Events, & Voice Console Output
```

---

## 5. Security & Failure Recovery

### Security Sandbox (`backend/app/security/sandbox.py`)
- **Forbidden Pattern Blocking:** Blocks destructive commands (`rm -rf`, `format c:`, `eval(`, `drop database`).
- **Autonomy Levels (0-4):** Enforces agent execution permission boundaries.
- **AST Python Sandbox:** Parses Python code using `ast.parse` to block dynamic code execution.
- **Path Jail Containment:** Restricts file access strictly to designated workspace directories.

### Phoenix Recovery Pipeline (`backend/app/recovery/phoenix_engine.py`)
- **Strategy 1:** Retry (Attempts 1-3)
- **Strategy 2:** Context Reset (Strip toxic tokens/state)
- **Strategy 3:** Reprompt (Lower temperature, simplify instructions)
- **Strategy 4:** Escalation (Notify Maya & user after maximum retries fail)

---

## 6. Docker & Deployment Architecture

Docker Compose (`docker-compose.yml`) orchestrates 6 containers:
1. `backend`: FastAPI app (`docker/Dockerfile`) running on port 8000.
2. `postgres`: PostgreSQL 16 database running on port 5432.
3. `redis`: Redis 7 event pub/sub engine on port 6379.
4. `qdrant`: Qdrant vector database on ports 6333/6334.
5. `ollama`: Local LLM inference server with NVIDIA GPU passthrough on port 11434.
6. `frontend`: Nginx web server serving static frontend files on port 3000.

---

## 7. Known Technical Debt & Discovered Risks

1. **Host Python Environment Missing Package:** Executing pytest on host Python encounters `RuntimeError: Form data requires "python-multipart" to be installed.`
2. **Coexistence of Legacy Code:** Root CLI scripts (`main.py`, `graph/agent_graph.py`, `agents/*.py`) exist alongside enterprise `backend/app` API.
3. **Mock Tool Implementations:** `ToolExecutor` currently returns structured mock output dicts for domain tools (e.g. stock lookup, AST sandbox).
4. **Hardware VRAM Limits:** Running high-parameter GGUF models alongside Whisper/Audio2Face on 4GB VRAM (RTX 3050) requires strict layer offloading configuration in Ollama/vLLM.

---
