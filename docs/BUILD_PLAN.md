# VELTRIX build plan: from prototype to a product that really works

Rule for every phase: **nothing ships unless it does a real job and a test proves it.** No simulated tools, no
hardcoded agent or tool data, no UI that claims something the backend did not do.

## Starting point (audited)

- 38 agents, 57 distinct tools. **20 real, 24 flagged simulated, 13 fake but unflagged.**
- Any tool without a handler returns `"success"` (fabricated).
- `ToolExecutor` emits **no events**, so the UI cannot show what an agent is doing.
- Agent, department, voice and stage data is hardcoded in four frontend files
  (`config/ui.js`, `agentProfiles.js`, `departments.js`, `pipelineStages.js`) as well as the YAML.
- Auth backend exists; no login screen; no per-user data isolation.

## Phase A status (done, verified)

Built and running:
- `backend/app/tools/registry.py`: 60 tools, each `ready` (27) or `unavailable` with a reason (33). Fabricating
  handlers were deleted, not flagged. Unknown tools return `unavailable`. A ready tool without a handler fails at import.
- `backend/app/events/run_events.py`: run context, bounded per-run history, per-user subscriptions, thread-safe delivery.
  A client may choose its run id, never one another user owns.
- Events emitted from the real code path: `run.started/finished`, `stage.entered` (classify, plan_tools, execute,
  compose, format, audit), `agent.handoff`, `tool.started/progress/finished`.
- API: `GET /api/catalog`, `GET /api/runs`, `GET /api/runs/{id}/events` (404 for other users' runs), `WS /ws/runs`
  (token required when `AUTH_MODE` is not off). Conversation replies carry `run_id`; `tools_ran` now lists only tools that
  really ran, `tools_unavailable` lists the rest.
- Frontend: tool cards (running, done, failed, unavailable, blocked, partial), agent progress popup (collapsible,
  bottom-sheet on phones, reduced-motion aware), "used N tools" summary on replies, live tool cards in the thread,
  pipeline rail and handoff banner driven by real events.
- One source of truth: avatar looks and browser-voice fallbacks moved into each agent's YAML (`presentation:`);
  `config/ui.js` deleted; departments, colours and tool labels come from `/api/catalog`.

Not in Phase A (still to do):
- Run events live in memory (bounded). They are lost on restart; persisting them to the database comes with Phase D
  (it needs the per-user tables).
- Approval modal and run-history drawer: the event types are reserved, but no ready tool needs approval yet.
- `tool.progress` is real but coarse (a message per tool; measured steps arrive with the Phase B tools).
- Nothing is marked `verified` until Phase C.

## Phase B status (built and verified live, not yet department-verified)

All 60 registered tools now have a real implementation; none is simulated, and every agent is fully equipped
(`/api/catalog`: 38 of 38 agents). Departments are still `verified: false` until Phase C measures them.

How each group works (see `backend/app/tools/impl/`):
- **Drafting** (`documents.py`): the model writes, the tool validates and saves a real file. Stubs under 60 words, CSS
  with imports/remote urls/unbalanced braces, and SVG with scripts/events/links are rejected or stripped.
- **Judgement** (`analysis.py`): retrieval + model, then checked against the evidence. Fact-check verdicts must cite
  real result numbers; bias, ethics and red-team findings are kept only if their quote appears in the text; geopolitical
  risk factors must cite sources. Citations come from what the fetched page declares, not from the model.
- **Engineering** (`engineering.py`): read-only shell allowlist (no pipes, jailed paths), pytest and pipeline runners
  (approval required), `ast`-based code review, secret/risky-call scan plus OSV.dev lookups for pinned dependencies,
  route listing from FastAPI's OpenAPI schema.
- **Finance** (`finance.py`): exact `Decimal` arithmetic on the user's figures; prices from Finnhub (needs the user's own
  free key, otherwise the tool says so).
- **Media** (`media.py`): WAV tones/chords/sweeps and rule-based MIDI generated from parameters; FFT analysis of WAV
  files (a generated 523 Hz tone is analysed back as 523 Hz); image inspection with Pillow.
- **Operations** (`operations.py`): real task creation, Phoenix recovery, session reset, per-user OKRs in Postgres.

Safety changes made alongside:
- **Approval flow**: `test_runner`, `pipeline_executor`, `context_reset`, `agent_restart` do not run until the user
  approves (modal in the UI; the request is re-sent with `approved_tools`). Destructive tools cannot be registered
  without an approval requirement.
- **Path jail** was a prefix match that also allowed the whole app directory; it is now real containment inside the
  workspace (symlinks resolved).
- **SSRF guard** on every tool that fetches a URL: private, loopback and link-local addresses are refused.
- **Search** no longer returns a made-up placeholder result when nothing is found.
- **Tool selector** reads descriptions from the registry. The old hand-written 8-entry dict gave every other tool the
  description "Domain-specific execution tool", so the model could not choose them.

Known limits (honest):
- The judgement tools use the local 3B model. Guards stop invented quotes/sources, but the model can still misjudge
  (it once cited "Eiffel Tower (Paris, Texas)" as support) or narrate a correct tool result wrongly. Phase C measures this.
- A tool that is skipped can still be *described* as done by the model ("Let's reset the context" when nothing ran).
  Run summaries and `tools_ran` show the truth; a reply-level guard is a Phase C item.
- Market prices need `FINNHUB_API_KEY`. Stooq now returns 404 and was removed. Wikimedia refuses this client; set
  `HTTP_USER_AGENT` to include contact details (no browser spoofing).
- Image generation is SVG drawn by the model, not a diffusion model; audio is a tone generator, not a music model.
- Test/pipeline runners execute project code with the app's privileges (time and file-size limits only). A real
  sandbox (container per run) is needed before this runs for other people.

## Phase C status (department verification: built, all 8 departments pass on qwen2.5:3b)

How it works (`backend/app/verification/`):
- Each department has a task suite in `suites/<department>.yaml` (10-16 realistic tasks, 85 in total). A task names an agent, a
  prompt, optional files/fixtures and what a correct outcome looks like in terms of the **tool's own result** (e.g.
  `plan_50_30_20.needs.spent == 1850`, `contained == false`, findings quote the text, tool needed approval and ran only after it),
  plus the reply.
- `python -m backend.app.verification.runner --department "Engineering"` (or `--all`) runs every task through the real pipeline
  with the real model and tools, against the `ai_org_test` database and throw-away folders (it refuses any other database).
- The bar (`store.py`): >= 85% of runnable tasks pass, >= 80% of the suite could run (tasks needing a missing key, search or
  search are *skipped* and never counted as passes), at least 10 tasks, **zero** tools that need approval running without it, **zero**
  replies still contradicting their own tool results.
- The result is saved with a fingerprint of the department's agent definitions, its tools (including trigger rules), the suite and
  the model. Change any of them and `/api/catalog` shows the department as **stale** until it is run again. The UI shows a
  checkmark on a department only when it is verified.

Latest recorded run (qwen2.5:3b): AI/Technology 14/16, Business 10/10, Central Ops 11/11, Creative 10/10, Engineering 12/12,
Knowledge 13/13 (re-run 2026-11-13 after the Neo4j removal; nothing skipped), Meta Intelligence 10/10, World Intelligence 11/11. Unapproved executions 0, contradicting
replies 0.

What the suites found and fixed (each was a real defect, not a test tweak):
- Maya's `task_dispatcher`, `system_health_audit` and `memory_retriever` were declared but could never be selected, and her tool
  results were dropped from the response; a task request was mis-routed to an unrelated specialist.
- Tools that took a **whole sentence as their input**: the jail checker (`Is ../../etc/passwd inside the workspace?`), the page
  readers (blocked by our own SSRF guard), the Python sandbox (tried to run the sentence as code) and the arXiv search.
- The budget calculator counted `50/30/20` in the question as an expense; unknown stock symbols lost `unknown_symbols`.
- The news fallback in `search_service.py` never worked (`ET` was never imported). SearXNG returned 403 (JSON off, limiter on).
  Search now caches and runs query variants one at a time. It uses free, keyless sources only.
- Replies that made things up: "I've created a task… assigned to Sentinel" with no tool, "last week we discussed…" with no memory
  found, "the tool has been approved" while it was waiting, a balanced ledger called unbalanced. The reply guard now **replaces**
  these with statements built from the tool results (it used to append a note under the false text).
- A small model leaves `selected_tools` empty for explicit commands ("Run ls", "add objective: …"). Explicit phrasings are now
  matched by trigger rules stored with each tool (`tools/triggers.py`); the model decides everything else. This took Meta
  Intelligence from 60% to 100% and World Intelligence from 82% to 100% between two runs.
- Judgement tools (bias, ethics, red-team, contradictions, risk briefings) return `[]` for a 3B model unless prompted with a worked
  example; with one they found the planted problems 3 runs out of 3. Drafting tools now retry once, telling the model why the
  first draft was rejected.

Known limits (honest):
- **Run-to-run variance is real.** Between consecutive runs a department moved by up to 20 points before the trigger rules, and
  2 of 85 tasks still fail on a typical run (aria "consistent statements" can report a conflict that is not there). A pass means
  "met the bar on the recorded run", not "never fails". Re-run before relying on it, and after any change to code.
- The fingerprint covers agents, tools, trigger rules, suite and model, but **not the Python code of the tools or pipeline**.
  Verification of a department can look current after a code change that was never re-tested.
- The suites are written by the same people who build the system; they are a regression gate, not an independent audit.
- Web research depends on free external search (self-hosted SearXNG, Google News RSS, Wikipedia). Free engines throttle one IP, and datacenter IPs are throttled harder, so expect gaps when hosted.
- Local model: a 4 GB GPU limits this to ~3B models (see the benchmark in the README of this phase's commit message).

## One source of truth (applies to every phase)

```
agent-definitions/*.yaml  +  tool registry (Python)  ->  /api/catalog  ->  frontend
```

- The tool registry declares for each tool: `name`, `label`, `description`, `input_schema`, `kind`
  (read | write | destructive), `needs_approval`, `status` (ready | unavailable), `category`.
- Departments, agent roster, tool labels and icons come from `/api/catalog`. The frontend config files are
  deleted, not synced. Adding an agent or tool means editing one place.
- Cosmetic data (avatar look, voice) lives in the YAML under `presentation:`, not in JS.

## Run events: how the UI knows what is happening

One event schema, emitted by the backend and consumed by the frontend. Events are emitted from the real code
path (not from the UI guessing).

| Event | When | Payload |
|---|---|---|
| `run.started` / `run.finished` | a request enters / leaves the pipeline | run id, user, agent, duration, outcome |
| `stage.entered` | each of the 5 pipeline stages | stage, agent |
| `agent.handoff` | one agent hands to another | from, to, reason |
| `tool.started` | before a tool runs | run id, agent, tool, input summary |
| `tool.progress` | long tools (search, scrape, tests) | step, done/total, message |
| `tool.finished` | after a tool runs | status (ok, error, unavailable, blocked), duration, result summary, sources |
| `approval.requested` / `approval.resolved` | a write or destructive tool wants a click | action, risk, preview |

Delivery: the existing telemetry WebSocket, authenticated and filtered to the logged-in user. Events are also
stored per run, so a refresh or a late join can replay "what happened".

## Frontend: tool usage you can see

1. **Tool activity strip** in the conversation thread. Each tool call is a card that goes
   queued -> running (animated) -> done / failed / unavailable. It shows the tool label, a short input summary,
   duration and a "show details" expand. Cards animate in and out with the existing motion system.
2. **Agent progress popup** (HUD panel, bottom corner, collapsible). Shows the active agent avatar, the current
   stage, the running tool, a progress bar for tools that report progress, and the handoff trail. It slides in
   when a run starts and settles away when it finishes. It never blocks the composer.
3. **Handoff transitions.** The existing handoff overlay is fed by real `agent.handoff` events.
4. **Approval modal.** For write or destructive tools the run pauses; the modal shows the exact action, the
   risk level and a preview, with Approve / Deny and a countdown. The decision is logged.
5. **Honest states.** Unavailable tools are shown as "unavailable", never as success. Errors show the real
   reason. A run with no tool use says so.
6. **Run history drawer.** Replays any past run's tool timeline from stored events, with sources and costs.
7. **Reduced motion and mobile.** Respect `prefers-reduced-motion`; the popup collapses to a bottom sheet.

## Phases

### Phase A: Tool integrity and the event spine
Backend
- Unknown tool returns `unavailable`, never `success`.
- Tool registry with the contract above; every tool migrated to it; the 13 unflagged fakes marked unavailable.
- `ToolExecutor` emits `tool.started/progress/finished`; pipeline emits `run.*`, `stage.entered`, `agent.handoff`.
- Store run events (per run, per user); `/api/runs/{id}/events`.
- `/api/catalog` (agents, departments, tools).

Frontend
- Typed event reducer + `useRunEvents` hook on the telemetry socket.
- Tool activity cards and the agent progress popup (read-only, driven by events).
- Replace the four hardcoded config files with data from `/api/catalog`.

Tests: registry contract test (every declared tool has a handler or is unavailable); executor event ordering;
reducer and component tests for each tool state; a test that fails if an agent declares an unknown tool.

### Phase B: Replace fake tools with real ones, one department at a time
Order: World Intelligence, Knowledge, AI/Technology, Meta Intelligence, Business, Engineering, Creative, Central Ops.

For each department:
1. Replace its fake tools with free, open-source implementations (document drafting with real LLM output,
   pytest/vitest runner in the sandbox, bandit/ruff/pip-audit, yfinance, real source-compare fact checking, etc.).
   Where no honest free tool exists, remove the agent from the product until one does.
2. Long tools report `tool.progress` so the popup shows real steps.
3. Write and destructive tools require approval.
4. Unit tests per tool against a real source or fixture.

### Phase C: Department verification gate
Per department, before it is marked ready:
- 10-15 realistic tasks with pass/fail checks (expected tools called, results used, no invented facts).
- Automated eval run; thresholds: >= 85-90% task success, 0 unapproved destructive actions, all failures reported.
- A UI pass: every tool in the department shows correct running/done/failed states and sensible transitions.
- Ready state is stored in the catalog; the UI shows "verified" only for departments that passed.

### Phase D: Accounts and isolation
- Login/register screen (cyber style), token handling, 401 -> login.
- `user_id` on sessions, memories, tasks, trajectories, runs; every query scoped; tests prove no cross-user reads.
- Run events and approvals scoped to the owner.

### Phase E: Install model
- Package manifest (agent, department, or bundle such as Maya): id, version, agents, tools, permissions,
  schedule, model.
- Install/uninstall per user, with a catalog browser UI (single agent, department combo, full bundle) and an
  install progress popup using the same event spine.
- Permissions are shown to the user before install.

### Phase F: Product layer
Usage metering and plan limits, billing module (provider-neutral), onboarding, privacy and data export/delete,
landing page, free-tier deployment, backups and monitoring.

## Definition of "ready" for a department

| Check | Bar |
|---|---|
| Every tool real or marked unavailable | 100% |
| Eval suite task success | >= 85-90% |
| Unapproved destructive actions | 0 |
| Silent wrong answers | 0 (failures are reported) |
| Each tool state visible in the UI | running, done, failed, unavailable, blocked |
| Tests green in CI | yes |

## Free and open source only (decision, 2026-11-13)

The project stays free to run and open source. Nothing in the default stack needs a paid account or a commercial API key.
- **Neo4j removed.** It only mirrored the agent definitions already in memory (routing) and a lookup tool nobody could feed. Routing now
  scores straight from the registry (`hybrid_router._structural_scores/_text_scores`). The knowledge graph is the existing PostgreSQL table
  `knowledge_graph_edges`; platform structure is re-derived from the agent definitions at start-up (ids `registry:*`), run-time knowledge
  is never touched by that sync. `knowledge_graph_query` works on it, so it no longer depends on an external service.
- **Fake vectors removed.** The `agent_knowledge` Qdrant collection stored random numbers as embeddings and was only ever read as text. Qdrant
  remains for real memory (`memory/manager.py`, real local embeddings).
- **Paid search keys removed.** Brave and Tavily support is gone. Search = SearXNG (self-hosted) -> Google News RSS -> Wikipedia, all keyless.
  Finnhub stays: its free tier needs only a free key, and quotes report `unavailable` without one.

## Phase D status (accounts and isolation: built, verified over real HTTP)

What exists now:
- **Sign-in screen** (sign in / create account, show-password, server messages, closed-registration state), token kept in
  `localStorage`, any 401 returns to the login screen, sign-out forgets the token, and the whole app remounts when the person
  changes so nothing from one account lingers on screen. `GET /api/auth/mode` tells the UI whether to ask for a login at all
  (`AUTH_MODE=off` keeps local use exactly as before).
- **Per-user data** (`user_id`, existing rows become the local owner's, added by `models/schema_upgrade.py` on start-up):
  tasks, memories (the vector index only knows the agent, so hits are re-checked against the owner in PostgreSQL), council
  meetings, daily reports, research runs, objectives (already), run events and approvals (already), memory-vault statistics.
- **Conversation sessions** belong to whoever first used the id (`SessionManager.claim`); anyone else gets 404, identical to a
  session that does not exist. Reset, handoff, agent-sync and chat all check it.
- **Files**: each account works in `workspace/users/<id>` and `documents/users/<id>`. The path jail, the readers, the shell and
  the document parser resolve against the caller's folder, so one user cannot read or overwrite another's files.
- **Platform-owner routes** (self-improvement, governance, implementations, evaluations, patterns, reflections, proposals, the
  platform event log, voice telemetry) need plan `owner` (`OWNER_EMAILS` at registration); ordinary accounts get 403.
  `/ws/telemetry` sends machine load to everyone and the platform event log only to the owner.
- **A hole closed on the way**: `POST /api/documents/parse` read any path on the server (including `.env`). It is now jailed to the
  caller's workspace.
- `ALLOW_REGISTRATION=false` closes sign-up. The LiveKit token ignores a client-chosen identity/room for signed-in users.

Evidence: `tests/test_user_isolation.py` (two real accounts through the real routes, tools, files, sessions, memory, admin
routes, schema upgrade), frontend `auth.test.jsx`, and a live run against a real server in `AUTH_MODE=required`
(23 checks, two accounts, owner account, hostile document paths).

Known limits (honest):
- **Tokens are stateless.** Sign-out forgets the token in that browser only; a copied token works until it expires
  (`ACCESS_TOKEN_TTL_MINUTES`, default 24 h). No refresh, no password reset, no email verification. Needs a mail service (Phase F).
- **`AUTH_MODE=optional` is not private**: every anonymous visitor shares one workspace. Use `required` for anything real.
- **Shared on purpose**: only the agent catalog and the platform's own knowledge (items owned by `local`, and the knowledge-graph rows about agents). Knowledge items written or researched by a user belong to that user (found while writing the agent test plan: the `knowledge_writer` tool and quick/deep research used to store a user's text in one pool everyone could search). The Atlas `event_listener` tool reads the platform event log and is now owner-only.
- **Shell and test-runner tools run with the app's privileges** inside the user's folder. The jail checks path arguments, it is not
  an OS sandbox. Before strangers can run them, move them into a container or gVisor sandbox (Phase F item).
- The background scheduler and the self-improvement loop act as the local owner; they never touch user rows, but they run on the
  same GPU, so one heavy user slows everyone. No quotas or rate limits per user yet (Phase F).
- Task ids (`TASK-007`) come from one global counter, so a user can infer roughly how many tasks the platform holds.
- Conversation history and session state are in server memory: a restart ends them (the first account to reuse an id after a
  restart would own it; ids are unguessable 128-bit values, so this is theoretical).

### Creating accounts (Phase D addendum)
With `AUTH_MODE=required` nobody can log in until an account exists. From the project folder:
- `docker exec -w /app ai_org_backend python -m backend.app.manage seed-test-accounts` makes `admin@veltrix.test` (administrator) and
  `user1@veltrix.test` / `user2@veltrix.test` (ordinary users) with random passwords printed once. Development only; refused when `ENV=production`.
- `... manage create-user --email you@example.com --admin` (asks for the password without echo), `list-users`, `set-password`,
  `promote`, `demote`, `deactivate [--reactivate]`.
- The login screen has **User** and **Admin** tabs. The Admin tab accepts only administrator accounts (plan `owner`), and public
  sign-up never creates one; administrators come from this command or from `OWNER_EMAILS` at registration.
