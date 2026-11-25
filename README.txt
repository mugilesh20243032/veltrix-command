==============================================================================
VELTRIX COMMAND
Self-hosted multi-agent AI platform  |  free and open-source  |  runs locally
==============================================================================

WHAT VELTRIX DOES (SHORT DESCRIPTION)
------------------------------------------------------------------------------
VELTRIX is a self-hosted AI platform where you talk (or type) to Maya, a
central companion, who answers directly or hands you to one of 38 specialist
agents across 8 departments (engineering, knowledge, business, AI/technology,
world intelligence, creative, meta intelligence, central operations).

The agents use real tools: system telemetry, code and secret scans, test
runners, budgets, ledgers, market quotes, web and academic search, document,
audio, image and music generation, a task center, memory and a knowledge
graph. Nothing is simulated.

Every reply is checked against what the tools actually returned. If the small
local language model invents a number, a history, an agent name, or promises
an action that never happened, the reply is replaced with what the tools
really said. Tools that change things (run tests, run a pipeline, reset a
conversation) ask for your approval first.

Each user has a private account: tasks, memory, files, conversations and
knowledge are isolated per user. There is a separate Admin sign-in for the
platform owner.

It runs entirely on your own machine with a local model. No paid API key is
needed.

STATUS: a personal project under active development. The agents, tools,
accounts and isolation work and are tested. It is not yet hardened for
strangers on the internet (see KNOWN LIMITS).


TECH STACK
------------------------------------------------------------------------------
Frontend        React 18, Vite, framer-motion, Vitest (served by nginx)
Backend         Python 3.10, FastAPI, SQLModel, LangGraph (agent pipeline)
AI model        Ollama running qwen2.5:3b locally on the GPU
                (a 4 GB GPU limits you to roughly 3B models)
Databases       PostgreSQL + pgvector (data, knowledge graph),
                Qdrant (semantic memory, fastembed local embeddings),
                Redis (cache and events)
Search          SearXNG (self-hosted metasearch), Google News RSS, Wikipedia,
                arXiv, OSV.dev  -- all free, no keys
Voice           faster-whisper (speech to text), Kokoro (text to speech)
Security        scrypt password hashing, signed JWT tokens, per-user data
                isolation, path jail, private-address (SSRF) guard
Infra           Docker Compose (backend, postgres, redis, qdrant, searxng,
                ollama, frontend), optional GPU profile
Testing         pytest (about 1,200 backend tests), Vitest (frontend),
                department verification suites (real model, real tools)
Optional key    Finnhub free tier, for market prices only


AGENTS
------------------------------------------------------------------------------
Central Operations   Maya (router/companion), Atlas (health), Phoenix (recovery)
Engineering          Architect, Arjun (database), Devon (dev), Shield (security),
                     Tara (frontend/CSS), Testy (tests)
Knowledge            Library, Mentor (code review), Sage (bias/ethics),
                     Scholar (papers)
Business/Economics   Finley (budget), Ledger (accounting), Scout (web pages),
                     Warren (markets)
AI/Technology        Aria (research/fact checks), Byte (GPU/VRAM), Felix
                     (pipelines), Oliver (open-source intel), Pixel (SVG),
                     Robo (automation), Sonic (audio)
World Intelligence   Ethan (tech news), Luna (briefings), Nova (news),
                     Orbit (search), Parker (trends), Sentinel (geopolitics)
Creative             Lens (images), Muse (music), Stella (stories),
                     Wesley (writing)
Meta Intelligence    Connector (API mesh), Historian (memory),
                     Skeptic (critique), Strategist (goals/OKRs)

Agents are YAML files in agent-definitions/. Their tools come from one
registry: backend/app/tools/registry.py.


QUICK START (DOCKER)
------------------------------------------------------------------------------
Needs Docker (NVIDIA Container Toolkit for GPU use; CPU works, slowly) and
about 10 GB of disk.

  1. cp .env.example .env            (then edit it, see CONFIGURATION)
  2. docker compose up --build -d
  3. docker exec ai_org_ollama ollama pull qwen2.5:3b
  4. cd frontend && npm install && npm run build

Open:
  Command console    http://localhost:3000
  API docs           http://localhost:8000/docs
  Health             http://localhost:8000/api/system/health
  SearXNG            http://localhost:8080

GPU profile:
  docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build -d

Notes:
  * Windows + Git Bash rewrites paths starting with "/" (e.g. -w /app).
    Use PowerShell or write -w //app.
  * The backend folder is mounted but the server does not hot-reload:
    "docker compose restart backend" after code changes, and
    "docker compose up -d backend" after .env changes.


ACCOUNTS
------------------------------------------------------------------------------
AUTH_MODE=off (default): nobody logs in; everything acts as one local owner.

To require accounts, set in .env:
  AUTH_MODE=required
  SECRET_KEY=<32+ random characters>
              python -c "import secrets; print(secrets.token_urlsafe(48))"
  OWNER_EMAILS=you@example.com
then: docker compose up -d backend

Create accounts (inside the backend container):
  docker exec -w /app ai_org_backend python -m backend.app.manage seed-test-accounts
        (admin + 2 users with random passwords printed once; dev only)
  docker exec -it -w /app ai_org_backend python -m backend.app.manage create-user --email you@example.com --admin
  docker exec -w /app ai_org_backend python -m backend.app.manage list-users

Other commands: set-password, promote, demote, deactivate.
The sign-in screen has a User tab and an Admin tab; the Admin tab only admits
administrator accounts.


CONFIGURATION (.env)
------------------------------------------------------------------------------
AUTH_MODE                    off | optional (shared demo) | required (private)
SECRET_KEY                   signs login tokens (32+ chars unless AUTH_MODE=off)
OWNER_EMAILS                 emails that become administrators on registration
ALLOW_REGISTRATION           false closes sign-up
LLM_MODEL                    Ollama model, default qwen2.5:3b
FINNHUB_API_KEY              free key for market prices (optional)
HTTP_USER_AGENT              e.g. VELTRIX/1.0 (you@example.com) -- Wikipedia
                             requires a contact
SEARXNG_SECRET               any long random string
BACKGROUND_ROUTINES_ENABLED  off by default (autonomous routines share the GPU)
CORS_ORIGINS                 allowed browser origins (never *)


USING IT
------------------------------------------------------------------------------
1. Sign in (or open the console in local mode).
2. Talk to Maya. Try: "Create a task to monitor system health every night",
   "How healthy is the system right now?", "Check GPU status".
3. When Maya recommends a specialist, press Connect. Ask "who are you?" to see
   its real role and tools.
4. Approve or deny when a tool asks first. Use New Session to start clean.
5. Browse Agent Network, Task Center, Memory Vault, Council & Briefings and
   Hardware Telemetry.

Tasks: if you name no agent, Maya assigns the task to the agent whose
designation clearly fits (e.g. "monitor system health" -> Atlas) and leaves it
unassigned when unclear. Assignment records the owner and queues the task;
agents do not run queued tasks by themselves yet.


TESTING AND VERIFICATION
------------------------------------------------------------------------------
Backend tests run in the container against a separate test database:
  docker exec ai_org_postgres createdb -U postgres ai_org_test      (once)
  docker exec -e TEST_DATABASE_URL=postgresql://postgres:postgres@postgres:5432/ai_org_test -w /app ai_org_backend python -m pytest tests -q

Frontend tests:        cd frontend && npm test

Department verification (real model, real tools, test database):
  docker exec -e TEST_DATABASE_URL=... -w /app ai_org_backend python -m backend.app.verification.runner --department "Engineering"
  (or --all)

Sample files for manual testing:
  docker exec -w /app ai_org_backend python -m backend.app.make_fixtures user1@veltrix.test

"Verified" means a department passed its task suite (>= 85% of runnable tasks,
>= 80% could run, >= 10 tasks, no unapproved executions, no replies
contradicting their tools). It goes stale when agents, tools, trigger rules,
the suite or the model change. The suites are written by the project's own
developers: a regression gate, not an independent audit.

Three backend tests currently fail for reasons unrelated to features (a
restore-session test, a model-wording test for "What is VRAM?", and a
Langfuse address check).

Manual test plans (checklists with expected results):
  docs/VELTRIX_Test_Plan.pdf          whole application
  docs/VELTRIX_Agent_Test_Cases.pdf   every agent, one at a time and combined


SECURITY AND PRIVACY
------------------------------------------------------------------------------
* scrypt password hashing, signed JWTs with expiry, rate-limited sign-in and
  sign-up.
* Hosted mode (AUTH_MODE=required): tasks, memories, meetings, reports,
  research, objectives, run events, conversation sessions, files and knowledge
  items belong to the account that made them. Each account works in its own
  workspace/users/<id> and documents/users/<id>.
* Platform-wide logs and the self-improvement routes need an administrator.
* File access is jailed to your folder; web tools refuse private/internal
  addresses; the code sandbox forbids dangerous calls; risky tools need your
  approval.
* .env, api_key.txt, *.db and credential files are git-ignored. Never commit
  them.


KNOWN LIMITS (READ BEFORE HOSTING)
------------------------------------------------------------------------------
* The default model is small (3B). Replies vary run to run; the guards make
  wrong ones safe, not right. Judge an agent by its tool results.
* Shell, pipeline and test-runner tools run with the app's privileges inside
  the user's folder. The jail checks paths but is not an OS sandbox. Put them
  in a container sandbox before strangers can use them.
* Tokens are stateless: signing out only forgets the token in that browser; a
  copied token works until it expires. No password reset or email
  verification yet.
* AUTH_MODE=optional is not private. Use "required" for anything real.
* No per-user quotas or rate limits on model use; one heavy user slows
  everyone on a shared GPU.
* Free web search is throttled per connection (more so from data-centre
  addresses). Agents say "no results" rather than invent any.


PROJECT LAYOUT
------------------------------------------------------------------------------
agent-definitions/    one YAML file per agent (role, tools, routing keywords)
backend/app/
  agents/             Maya's pipeline, runtime, routing, reply guard, identity
  api/                REST and WebSocket routes
  guards/             runtime guard checks
  tools/              tool registry, executor, trigger rules, task assignment
  verification/       department suites (YAML), runner, stored results
  knowledge/ memory/  knowledge graph (PostgreSQL), semantic memory (Qdrant)
  security/ models/   auth, jail, sandbox, tables, schema upgrades
  manage.py           account command line
frontend/src/         React console
tests/                backend tests
docs/                 BUILD_PLAN, architecture notes, test-plan PDFs
docker/               Dockerfile and SearXNG settings

Roadmap (docs/BUILD_PLAN.md): phases A-D are done (tool registry and run
events, real tools, department verification, accounts and isolation).
E (install/package model) and F (billing, onboarding, deployment) are next.


LICENSE
------------------------------------------------------------------------------
Intended license: Apache 2.0 (free for personal and commercial use). There is
no LICENSE file in the repository yet; add one before publishing.
