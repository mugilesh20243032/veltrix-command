# CODEBASE AUDIT — Autonomous AI Organization

**Audit Date:** August 17, 2026  
**Auditor:** Antigravity AI  
**Target Architecture:** Continuous 24/7 Autonomous AI Ecosystem (35+ Specialized Agents, Local GPU LLM, Atlas Monitoring, Phoenix Recovery, Multi-Tier Memory, Voice Engine)

---

## 1. Executive Summary

The existing repository is a single-session, voice-assisted automation prototype built with LangGraph, LangChain, Playwright, Faster-Whisper, Kokoro TTS, Qdrant, and optional NVIDIA Audio2Face gRPC integration. 

While the existing codebase demonstrates functional foundational components (such as browser automation, STT/TTS abstractions, and document generation), it is **not architected for a multi-agent continuous autonomous organization**. The existing system relies on hard-coded router logic, mock outputs, monolithic class structures, synchronous blocking loops, missing task persistence, missing failure recovery, and zero agent-to-agent collaboration mechanisms.

This document details the audit of the current codebase and specifies how each component will be refactored into the target architecture.

---

## 2. Environment & Hardware Detection

- **Operating System:** Windows 11 (Host) / Linux (Docker Containers)
- **Host System RAM:** 31.73 GB
- **Physical GPU:** NVIDIA GeForce RTX 3050 (4096 MiB / 4 GB VRAM)
- **Host GPU Driver Version:** 561.09+
- **Inference Strategy:** Hybrid VRAM + RAM Offloading (llama-cpp-python / vLLM / Ollama API) targeting GGUF Q4_K_M quantized models (e.g. Qwen 2.5 7B/14B, Phi-3, or Llama-3.1-8B) offloading active layers to RTX 3050 VRAM while maintaining context in 32GB system memory.

---

## 3. Existing Repository Structure Audit

```
voice_agent_project/
├── agents/
│   ├── document_agent.py    # Hardcoded document generation wrapper
│   ├── job_agent.py         # Mock LinkedIn job search & application
│   ├── memory_agent.py      # Basic vector memory query helper
│   ├── planner_agent.py     # Hardcoded string-matching router (if "job" in input...)
│   ├── resume_agent.py      # Stub resume evaluator
│   ├── scraper_agent.py     # Wrapper for scraper module
│   ├── system_agent.py      # Direct shell command runner
│   └── web_agent.py         # Search module caller
├── docker/
│   └── Dockerfile           # python:3.10-slim base with PyTorch cu130 and Playwright
├── docker-compose.yml       # Services: voice_agent, qdrant, audio2face
├── documents/               # File output mount
├── downloads/               # Scraper download mount
├── graph/
│   └── agent_graph.py       # Monolithic LangGraph StateGraph (hardcoded 6 nodes)
├── llm/
│   └── model_loader.py      # LlamaCpp GGUF loading utility
├── main.py                  # CLI input loop (input("User: "))
├── memory/
│   └── vector_store.py      # Qdrant client wrapper (mock embeddings [0.1]*1536)
├── models/                  # Local GGUF models path
├── modules/
│   ├── avatar_module.py     # NVIDIA Audio2Face gRPC stub
│   ├── browser_module.py    # Playwright async browser singleton
│   ├── document_module.py   # fpdf2, python-docx, python-pptx generator
│   ├── scraper_module.py    # ScrapeGraphAI / Crawl4AI stubs
│   ├── search_module.py     # Serper API wrapper
│   └── voice_module.py      # Faster-Whisper & Kokoro TTS stubs
├── qdrant_data/             # Local vector store volume
└── requirements.txt         # 42 python package dependencies
```

---

## 4. Reusable vs. Obsolete vs. Dangerous Components

| Component | Status | Analysis & Action Plan |
|---|---|---|
| `modules/browser_module.py` | **Reusable** | Retain Playwright browser lifecycle manager; wrap inside dedicated `WebBrowsingTool` for agent runtimes. |
| `modules/document_module.py` | **Reusable** | Retain `fpdf2`, `python-docx`, `python-pptx` generation logic; wrap inside standard `DocumentTool` interface. |
| `modules/search_module.py` | **Reusable** | Retain Serper API integration; convert to standard tool interface. |
| `modules/voice_module.py` | **Refactorable** | Upgrade Faster-Whisper and Kokoro integration; decouple from blocking main loop into streaming async Voice API service. |
| `llm/model_loader.py` | **Refactorable** | Replace hard-coded model path strings with dynamic `LLMProvider` abstraction supporting local GPU OpenAI-compatible server (vLLM / Ollama / llama.cpp server) with dynamic telemetry. |
| `agents/planner_agent.py` | **Obsolete** | **REMOVE**. Hard-coded `if "job" in input` string logic cannot scale to 35+ agents. Replace with dynamic `AgentRegistry` and Maya conversational routing. |
| `graph/agent_graph.py` | **Obsolete** | **REMOVE**. Hard-coded fixed-node state graph prevents dynamic agent-to-agent collaboration. Replace with event-driven `AgentRuntime` + workflow engine. |
| `agents/system_agent.py` | **Dangerous** | Contains raw `subprocess.run(command, shell=True)`. Security risk. Needs strict sandboxing, level-based permissions, and confirmation boundaries. |
| `memory/vector_store.py` | **Refactorable** | Replace mock vector `[0.1]*1536` with proper local embedding model (e.g. `bge-small-en-v1.5` or `nomic-embed-text`) and multi-tier memory schema. |

---

## 5. Technical Debt & Architectural Problems

1. **Monolithic Hardcoded Routing:**  
   `PlannerAgent` relies on basic keyword matching (`if "job" in intent_lower`). Adding 35+ specialized agents would result in thousands of unmaintainable `elif` blocks.
2. **Synchronous CLI Input Loop:**  
   `main.py` uses `input("User (Voice/Text Command): ")`, blocking background tasks and preventing continuous multi-agent execution.
3. **Mock Embeddings & Fake Functionality:**  
   Vector retrieval uses `[0.1] * 1536` dummy vectors; TTS/Avatar write stub strings (`"SIMULATED_WAV_DATA"`); HITL simulates terminal input instead of API events.
4. **Lack of Database Persistence & Task State:**  
   There is no relational database (PostgreSQL/SQLAlchemy). Active state is ephemeral in memory; restarting Docker wipes current executions.
5. **No Event Bus or Failure Recovery:**  
   Errors trigger crude retry loops (`retry_count += 1`) inside graph nodes. There is no Atlas monitoring agent or Phoenix recovery engine to diagnose root causes or reassign tasks.
6. **Coupled Frontend/Backend:**  
   No FastAPI backend API exists to serve external UI clients, WebSockets, or continuous observability dashboards.

---

## 6. Security & Sandboxing Audit

1. **Unsafe Command Execution:** `SystemAgent` executes host shell commands with `shell=True`. Although a list of forbidden strings exists (`rm -rf`, `format`), command injection (`; rm -rf /`, `$(...)`) is trivial.
2. **Missing Auth & Permissions:** APIs and agent execution contexts lack authentication, token validation, and agent permission boundary checks.
3. **Hard-coded Secrets:** API key handling relies on unvalidated environment variables without audit logging.

---

## 7. Performance & Resource Audit

1. **VRAM Constraints (4 GB RTX 3050):**  
   Running raw PyTorch models directly alongside whisper and audio2face can overflow 4GB VRAM.
   **Solution:** Use GGUF models offloading ~16–24 layers to GPU while running 4-bit quantization, and query local LLM via an optimized local HTTP server endpoint.
2. **Blocking Operations:**  
   Synchronous HTTP searches and document builds block asyncio event loops. All tool executions must run in `asyncio.to_thread` or async clients.

---

## 8. Migration & Refactoring Strategy

We will transform the codebase incrementally without breaking functionality:
1. **Phase 1:** Build Docker + FastAPI core backend framework + PostgreSQL database schema.
2. **Phase 2:** Implement `LLMProvider` with Local GPU inference support & hardware telemetry.
3. **Phase 3:** Introduce YAML declarative agent definitions, `AgentRegistry`, and `AgentRuntime`.
4. **Phase 4:** Build Maya central AI, Task System, Event Bus, Atlas monitoring, and Phoenix recovery.
5. **Phase 5:** Build multi-tier memory, voice console, 35+ specialized agents, world intelligence, weekly AI council, and React frontend dashboard.

---

*Signed off by Antigravity AI Architecture Team*
