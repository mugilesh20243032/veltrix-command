# Autonomous AI Organization — Self-Hosted GPU Multi-Agent Platform

A production-oriented, self-hosted, GPU-accelerated, multi-agent AI platform built using top-tier open-source components with **zero mandatory paid API keys**.

---

## 🌟 Core Architecture

```text
Frontend (React Console & Voice Orb)
    │
    ▼
FastAPI Gateway (v1 REST, WebSockets, SSE)
    │
    ▼
Maya Orchestrator (LangGraph Router & Intent Classifier)
    │
    ├──► Agent Registry (38 Declarative Agents in YAML)
    ├──► Task Manager & State Machine (PostgreSQL + Redis)
    └──► Tool Registry (Unified Tool Dispatcher & Risk Policies)
            │
            ├──► Search Gateway (SearXNG Metasearch Primary + DDG Fallback)
            ├──► Browser Gateway (Playwright Instance Pooling Service)
            ├──► Academic Research Gateway (ArXiv, OpenAlex, Semantic Scholar)
            ├──► Secure Sandbox (Policy Validator + AST + Docker Sandbox)
            ├──► Document Intelligence (Docling / PyPDF / Chunking Pipeline)
            ├──► Local Voice Engine (faster-whisper STT + Kokoro/Piper Local TTS)
            └──► LLM Gateway (LiteLLM / SGLang / Ollama Local GPU Capabilities)
```

---

## 🚀 Quick Start (Local & Docker)

### 1. Clone & Configure Environment

```bash
git clone https://github.com/your-org/voice_agent_project.git
cd voice_agent_project
cp .env.example .env
```

### 2. Start Self-Hosted Stack via Docker Compose

```bash
docker compose up --build -d
```

Access the platform:
- **Frontend Command Console & Voice Mode**: [http://localhost:3000](http://localhost:3000)
- **FastAPI OpenAPI Documentation**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **System Health Status**: [http://localhost:8000/api/system/health](http://localhost:8000/api/system/health)
- **SearXNG Metasearch Console**: [http://localhost:8080](http://localhost:8080)

---

## ⚡ Local GPU Acceleration Setup

To run SGLang / Ollama with CUDA acceleration on NVIDIA GPUs:

### 1. Install NVIDIA Container Toolkit

Ensure the NVIDIA Container Toolkit is installed on the host OS:
```bash
sudo apt-get update && sudo apt-get install -y nvidia-container-toolkit
sudo systemctl restart docker
```

### 2. Launch GPU Profile

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build -d
```

---

## 📦 Service Architecture Overview

| Container | Image | Purpose | Port |
| :--- | :--- | :--- | :--- |
| `backend` | Python 3.10 / FastAPI | Core API, Maya Orchestrator, LangGraph DAG, Tool Registry | 8000 |
| `postgres` | `pgvector/pgvector:pg16` | Persistent Relational & Vector Memory Database | 5432 |
| `redis` | `redis:7-alpine` | Cache, Session State, Pub/Sub Event Bus | 6379 |
| `qdrant` | `qdrant/qdrant:latest` | Vector Memory Storage | 6333 |
| `searxng` | `searxng/searxng:latest` | Self-Hosted Open-Source Metasearch Backend | 8080 |
| `ollama` | `ollama/ollama:latest` | Local GPU Inference Engine | 11434 |
| `frontend` | `nginx:alpine` | React Command Console & Immersive Voice Orb UI | 3000 |

---

## 🔬 Testing & Verification

Run the test suite across all gateways, tools, and orchestration logic:

```bash
python -m pytest tests/test_agents.py tests/test_api.py
```

### API Endpoint Summary
- `GET /api/v1/search?q=query` — SearXNG Metasearch
- `GET /api/v1/research/academic?q=query` — ArXiv & OpenAlex Academic Search
- `POST /api/v1/conversations` — Maya Intent Classifier & Agent Handoff
- `POST /api/v1/documents/parse` — Document Parsing & Chunking
- `POST /api/v1/voice/transcribe` — Speech-To-Text Transcription
- `POST /api/v1/voice/synthesize` — Text-To-Speech Audio Synthesis
- `GET /api/v1/system/health` — Complete Infrastructure Health Status

---

## 🛡️ License

Released under the **Apache 2.0 Permissive Open Source License**. Free for personal and enterprise deployment.