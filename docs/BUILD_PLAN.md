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
