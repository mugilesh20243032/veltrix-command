# VELTRIX COMMAND

A self-hosted, multi-agent AI platform: you talk (or type) to **Maya**, a central companion, who routes you to one of **38 specialist agents** across 8 departments. The agents use **real tools** (system telemetry, code scans, test runners, budgets, ledgers, market quotes, web search, document and media generation...), and every reply is checked against what those tools actually returned.

It runs entirely on free, open-source components on your own machine, with a local language model. **No paid API key is needed** to run it.

> **Status: a personal project under active development.** The agents, tools, accounts and per-user isolation work and are tested (see [Testing](#testing-and-verification)). It is **not yet hardened for strangers on the internet**: see [Known limits](#known-limits-read-before-hosting).

---

## Screenshots

Captured from the current build (December 2026) on an RTX 3050 laptop with the local model, using a fresh demo account.

**Maya routes a question to a specialist, who answers from a real tool.** "Check GPU status": Maya suggests Byte, you accept the hand-off, and Byte's figures come from the GPU telemetry tool it ran (*used 1 tool*); the pipeline on the right shows each stage as it happens.

![Hand-off from Maya to Byte, answered from the GPU telemetry tool](docs/screenshots/handoff-and-tool-answer.png)

| Command center | Agent network (38 specialists, 8 departments) |
|---|---|
| ![Command center](docs/screenshots/command-center.png) | ![Agent network](docs/screenshots/agent-network.png) |
| **Hardware telemetry** (live VRAM, RAM, CPU, temperature, services) | **Sign in** (User and Admin tabs, per-user isolation) |
| ![Hardware telemetry](docs/screenshots/hardware-telemetry.png) | ![Sign in](docs/screenshots/sign-in.png) |

## What it does

- **Chat and voice** with Maya, who answers directly, creates tasks, reads system health, and recommends or hands you to a specialist (you accept the hand-off; nobody is connected without saying yes).
- **38 specialists in 8 departments**, each with its own role and tools. 60 registered tools, all real (nothing simulated).
- **Honest replies.** A small local model will happily claim things that did not happen, so the platform checks every answer against the tool results: invented numbers, invented history, promised actions with nothing behind them, wrong agent names, and canned text served when the model did not answer are all replaced with what the tools really said.
- **Approvals.** Tools that change things (run tests, run a pipeline, reset a conversation, restart a session) ask first and run only after you approve.
- **Live run view.** Tool cards, progress and hand-offs appear as they happen, scoped to your own runs.
- **Task Center.** Tasks you create (by hand or through Maya) are stored per user. When you name no agent, Maya assigns the task to the agent whose designation clearly fits ("monitor system health every night" goes to Atlas) and leaves it unassigned when the fit is unclear.
- **Accounts.** Sign in / create an account, separate User and Admin sign-in, and strict per-user isolation of tasks, memory, sessions, files and knowledge.
- **Memory, knowledge and council.** Semantic memory (Qdrant, local embeddings), a PostgreSQL knowledge graph of the platform itself, a knowledge base built from real research, council meetings and daily briefings.
- **Department verification.** Each department has a task suite that must pass before the UI shows it as *verified*; a verified badge goes stale when agents, tools, the suite or the model change.

## The agents

| Department | Agents |
| :--- | :--- |
| Central Operations | Maya (router and companion), Atlas (health monitoring), Phoenix (failure recovery) |
| Engineering | Architect, Arjun (database), Devon (dev), Shield (security), Tara (frontend/CSS), Testy (tests) |
| Knowledge | Library, Mentor (code review), Sage (bias and ethics), Scholar (papers) |
| Business / Economics | Finley (budget), Ledger (accounting), Scout (web pages), Warren (markets) |
| AI / Technology | Aria (research and fact checks), Byte (GPU/VRAM), Felix (pipelines), Oliver (open-source intel), Pixel (SVG), Robo (automation), Sonic (audio) |
| World Intelligence | Ethan (tech news), Luna (briefings), Nova (news), Orbit (search), Parker (trends), Sentinel (geopolitics) |
| Creative | Lens (images), Muse (music), Stella (stories), Wesley (writing) |
| Meta Intelligence | Connector (API mesh), Historian (memory), Skeptic (critique), Strategist (goals/OKRs) |

Agents are declarative YAML files in [agent-definitions/](agent-definitions/); their tools come from one registry ([backend/app/tools/registry.py](backend/app/tools/registry.py)), which also feeds the catalog the UI reads.

## How a message flows

```text
Browser (React console, voice)                       WebSocket: live run events, telemetry
        │  REST  /api/...  (JWT when AUTH_MODE=required)
        ▼
FastAPI  ──►  Maya's LangGraph pipeline
              intent classifier → tool selector → execution → formatter → auditor
                    │                    │
        identity / out-of-role      deterministic trigger rules
        answers (no model)          + the model for fuzzy requests
                    ▼
        Tool executor (60 real tools, approvals, path jail, SSRF guard)
                    ▼
        Reply guard + runtime guard: reply is compared with the tool results
        and replaced where it contradicts them
                    ▼
Local model (Ollama, qwen2.5:3b)    PostgreSQL    Qdrant    Redis    SearXNG
```

## Quick start (Docker)

You need Docker with the NVIDIA Container Toolkit for GPU use (CPU also works, slowly), and about 10 GB of disk.

```bash
git clone <this repository>
cd voice_agent_project
cp .env.example .env            # then edit it, see "Configuration" below
docker compose up --build -d
docker exec ai_org_ollama ollama pull qwen2.5:3b     # the default local model
```

Build the web console once (it is served as static files from `frontend/dist`):

```bash
cd frontend && npm install && npm run build
```

Then open:

| What | URL |
| :--- | :--- |
| Command console | http://localhost:3000 |
| API docs (OpenAPI) | http://localhost:8000/docs |
| Health | http://localhost:8000/api/system/health |
| SearXNG (search backend) | http://localhost:8080 |

For GPU acceleration add the GPU profile: `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build -d`.

> **Windows with Git Bash:** it rewrites paths that start with `/` (for example `-w /app`). Use PowerShell, or write `-w //app`.

> **After changing code or `.env`:** the backend folder is mounted into the container but the server does not hot-reload. Use `docker compose restart backend` for code, and `docker compose up -d backend` for new `.env` values.

### Accounts

With `AUTH_MODE=off` (the default) nobody logs in and everything acts as one local owner. To require accounts, set in `.env`:

```bash
AUTH_MODE=required
SECRET_KEY=<at least 32 random characters>      # python -c "import secrets; print(secrets.token_urlsafe(48))"
OWNER_EMAILS=you@example.com                    # registers as the platform owner
```

then `docker compose up -d backend`. Create accounts from the command line:

```bash
docker exec -w /app ai_org_backend python -m backend.app.manage seed-test-accounts       # admin + 2 users, random passwords printed once (dev only)
docker exec -it -w /app ai_org_backend python -m backend.app.manage create-user --email you@example.com --admin
docker exec -w /app ai_org_backend python -m backend.app.manage list-users
```

`manage` also has `set-password`, `promote`, `demote` and `deactivate`. The sign-in screen has a **User** tab and an **Admin** tab; the Admin tab only admits administrator accounts.

## Configuration

Copy [.env.example](.env.example); the settings you will touch most:

| Setting | Meaning |
| :--- | :--- |
| `AUTH_MODE` | `off` (local, no login), `optional` (demo: every anonymous visitor shares one workspace), `required` (hosted: private accounts) |
| `SECRET_KEY` | Signs login tokens. Required (32+ characters) unless `AUTH_MODE=off` and `ENV=development` |
| `OWNER_EMAILS` | Comma-separated emails that become administrators when they register |
| `ALLOW_REGISTRATION` | `false` closes sign-up (existing accounts still log in) |
| `LLM_MODEL` | Ollama model, default `qwen2.5:3b` (a 4 GB GPU limits you to roughly 3B models) |
| `FINNHUB_API_KEY` | Free key for market prices; without it finance agents say prices are unavailable |
| `HTTP_USER_AGENT` | How tools identify themselves to websites; include a contact such as `VELTRIX/1.0 (you@example.com)` (Wikipedia requires one) |
| `SEARXNG_SECRET` | Any long random string for the bundled SearXNG |
| `BACKGROUND_ROUTINES_ENABLED` | Off by default. The autonomous news/markets/health routines use the shared GPU and only save results a tool really returned |
| `CORS_ORIGINS` | Browser origins allowed to call the API (never `*`) |

## Using it

1. Sign in (or just open the console in local mode).
2. Say or type something to Maya. Try *"Create a task to monitor system health every night"*, *"How healthy is the system right now?"*, or *"Check GPU status"*.
3. When Maya recommends a specialist, press **Connect**. Ask the specialist for what it is for; ask *"who are you?"* to see its real role and tools.
4. Approve or deny when a tool asks first. Watch tool cards and hand-offs as they run. Use **New Session** to start clean.
5. Browse **Agent Network** (verified badges, tools), **Task Center**, **Memory Vault**, **Council & Briefings** and **Hardware Telemetry**.

## Testing and verification

All backend tests run inside the container against a **separate test database** (never the dev database):

```bash
docker exec ai_org_postgres createdb -U postgres ai_org_test        # once
docker exec -e TEST_DATABASE_URL=postgresql://postgres:postgres@postgres:5432/ai_org_test -w /app ai_org_backend python -m pytest tests -q
```

| Check | Command |
| :--- | :--- |
| Frontend tests | `cd frontend && npm test` |
| Department verification (real model, real tools, test database) | `docker exec -e TEST_DATABASE_URL=... -w /app ai_org_backend python -m backend.app.verification.runner --department "Engineering"` (or `--all`) |
| Sample files for manual testing | `docker exec -w /app ai_org_backend python -m backend.app.make_fixtures user1@veltrix.test` |

- **What "verified" means:** a department passes when at least 85% of its runnable tasks pass, at least 80% could run (skipped tasks never count as passes), it has at least 10 tasks, no approval-needing tool ran without approval, and no reply still contradicted its tools. The result is stored with a fingerprint of the agents, tools, trigger rules, suite and model, and shows as *stale* when any of them changes. The suites are written by the project's own developers: they are a regression gate, not an independent audit.
- **Known test noise:** three backend tests fail on this setup for reasons unrelated to features (a restore-session test, a model-wording test for "What is VRAM?", and a Langfuse address check).
- **Manual test plans** (checklists with expected results): [docs/VELTRIX_Test_Plan.pdf](docs/VELTRIX_Test_Plan.pdf) for the whole application and [docs/VELTRIX_Agent_Test_Cases.pdf](docs/VELTRIX_Agent_Test_Cases.pdf) for every agent, one at a time and in combination.

## API overview

All routes are under `/api` and need a bearer token when `AUTH_MODE=required` (health and `/auth/*` are public).

| Area | Routes |
| :--- | :--- |
| Accounts | `GET /auth/mode`, `POST /auth/register`, `POST /auth/login`, `GET /auth/me` |
| Chat | `POST /conversations`, `/conversations/reset`, `/conversations/agent`, `/conversations/handoff/pending`, `/conversations/handoff/accept` |
| Agents and catalog | `GET /agents`, `GET /agents/{key}`, `GET /catalog` |
| Tasks | `GET/POST/DELETE /tasks`, `GET/DELETE /tasks/{id}` |
| Runs | `GET /runs`, `GET /runs/{id}/events`, WebSocket `/ws/runs` |
| Memory and knowledge | `GET /memory/{agent}`, `GET /knowledge`, `GET /insights/memory`, `GET /insights/runtime` |
| Council and reports | `GET /council/meetings`, `POST /council/conduct`, `GET /reports/daily`, `POST /reports/daily/generate` |
| Search and documents | `GET /search`, `GET /research/academic`, `POST /research/deep`, `POST /documents/parse` (your own workspace only) |
| Voice | `POST /voice/synthesize`, `POST /voice/transcribe`, WebSocket `/voice/stream` |
| System | `GET /system/health`, `GET /system/telemetry`, WebSocket `/ws/telemetry` |
| Owner only | `/events`, `/voice/telemetry`, and the self-improvement routes (`/proposals`, `/governance`, `/implementations`, `/evaluations`, `/patterns`, `/reflections`) |

## Security and privacy model

- **Accounts:** scrypt password hashing, signed JWTs (HS256, expiry required), login and sign-up rate limits, constant-time failure for unknown accounts.
- **Isolation (hosted mode):** tasks, memories, meetings, reports, research, objectives, run events, conversation sessions, files and knowledge items belong to the account that made them. Conversation sessions belong to whoever started them; another user gets the same 404 as for a session that does not exist. Each account works in its own `workspace/users/<id>` and `documents/users/<id>`.
- **Owner routes:** platform-wide logs and the self-improvement system need an administrator account.
- **Tool safety:** file access is jailed to your folder; web tools refuse private and internal addresses; the code sandbox forbids dangerous calls; risky tools need your approval.
- **Secrets:** `.env`, `api_key.txt`, `*.db` and credential files are git-ignored. Never commit them.

## Known limits (read before hosting)

- The default local model is small (3B). Replies vary from run to run; the guards make wrong ones safe, not right. Judge an agent by its tool results.
- **Shell, pipeline and test-runner tools run with the app's privileges** inside the user's folder; the jail checks path arguments but is not an OS sandbox. Put them in a container sandbox before strangers can use them.
- Tokens are stateless: signing out forgets the token in that browser, and a copied token works until it expires. There is no password reset or email verification yet.
- `AUTH_MODE=optional` is not private. Use `required` for anything real.
- No per-user quotas or rate limits on model use; one heavy user slows everyone on a shared GPU.
- Free web search (self-hosted SearXNG, Google News RSS, Wikipedia) is throttled per connection and more so from data-centre addresses; agents say "no results" rather than invent any.
- Assigning a task to an agent records the owner and queues it; agents do not execute queued tasks by themselves yet.

## Project layout

```text
agent-definitions/    one YAML file per agent (role, tools, routing keywords)
backend/app/
  agents/             Maya's pipeline, runtime, routing, reply guard, identity answers
  api/                REST and WebSocket routes
  guards/             runtime guard checks (numbers, state, freshness, identity, evidence)
  tools/              tool registry, executor, trigger rules, task assignment, implementations
  verification/       department suites (YAML), runner, stored results
  knowledge/ memory/  knowledge graph (PostgreSQL), semantic memory (Qdrant)
  security/ models/   auth, jail, sandbox, tables, schema upgrades
  manage.py           account command line
frontend/src/         React console (sign-in, command centre, agents, tasks, runs, telemetry)
tests/                backend tests
docs/                 BUILD_PLAN, architecture notes, test-plan PDFs
docker/               Dockerfile and SearXNG settings
```

## Free and open-source stack

FastAPI, SQLModel, LangGraph, PostgreSQL + pgvector, Redis, Qdrant (with fastembed embeddings), Ollama (qwen2.5), SearXNG, faster-whisper (speech-to-text), Kokoro (text-to-speech), React 18 + Vite + framer-motion, pytest and Vitest. The only optional external key is a free Finnhub key for market prices.

## Documents

- [docs/BUILD_PLAN.md](docs/BUILD_PLAN.md): the phase plan (A tool registry and run events, B real tools, C department verification, D accounts and isolation are done; E install/package model and F billing, onboarding and deployment are next), with an honest status and limits section for each phase.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/PRODUCT_STRATEGY.md](docs/PRODUCT_STRATEGY.md): design and direction (parts of the older documents pre-date the current implementation).

## License

Intended license: Apache 2.0 (free for personal and commercial use). There is no `LICENSE` file in the repository yet; add one before publishing.
