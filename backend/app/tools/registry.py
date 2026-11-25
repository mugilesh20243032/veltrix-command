"""
The single declaration of every tool an agent can use.

A tool is either ``ready`` (a real implementation exists and produces real output) or ``unavailable`` (there is
no honest implementation yet). Unavailable tools are never executed and never return invented data; they say so.
When a tool gets a real implementation, flip its status here and add a test. The agent roster, the API catalog
and the UI all read from this registry, so nothing else lists tools.
"""
import re
from dataclasses import asdict, dataclass, replace
from typing import Dict, List, Optional, Sequence, Tuple

from backend.app.tools.triggers import TRIGGERS

READY = "ready"
UNAVAILABLE = "unavailable"

READ = "read"            # observes only
WRITE = "write"          # stores or creates something
DESTRUCTIVE = "destructive"  # changes or removes something that may be hard to undo


@dataclass(frozen=True)
class ToolSpec:
    name: str
    label: str
    description: str
    category: str
    kind: str = READ
    status: str = READY
    reason: str = ""            # why it is unavailable / what is needed
    needs_approval: bool = False
    approval_prompt: str = ""   # what the user is shown before approving
    triggers: Tuple[str, ...] = ()   # phrasings that unambiguously mean "use this tool" (see tools/triggers.py)

    def public(self) -> dict:
        data = asdict(self)
        data.pop("triggers", None)       # an implementation detail, not something the catalog or UI needs
        return data


def _ready(name, label, description, category, kind=READ, needs_approval=False, approval_prompt="") -> ToolSpec:
    assert not needs_approval or approval_prompt, f"{name}: a tool that needs approval must say what it will do"
    assert kind != DESTRUCTIVE or needs_approval, f"{name}: a destructive tool must need approval"
    return ToolSpec(name, label, description, category, kind, READY, "", needs_approval, approval_prompt)


def _off(name, label, description, category, reason, kind=READ) -> ToolSpec:
    """Declare a tool that has no honest implementation yet. (None at present: every tool below is implemented.)"""
    return ToolSpec(name, label, description, category, kind, UNAVAILABLE, reason, False)


_SPECS: List[ToolSpec] = [
    # ── Web & research (real) ────────────────────────────────────────────────────────────────────────────────
    _ready("web_search", "Web search", "Searches the web with several query variants and returns sources.", "Research"),
    _ready("deep_search", "Deep research", "Multi-step research that gathers and synthesises several sources.", "Research"),
    _ready("page_reader", "Page reader", "Reads the text of a web page.", "Research"),
    _ready("browser_automation", "Browser reader", "Opens a page in a headless browser and extracts its text.", "Research"),
    _ready("scraper", "Page scraper", "Extracts the text of a page.", "Research"),
    _ready("arxiv_paper_search", "Paper search", "Searches academic papers.", "Research"),
    _ready("arxiv_search", "Paper search", "Searches academic papers.", "Research"),
    _ready("emerging_tech_scanner", "Tech scanner", "Searches the web for recent breakthroughs on a topic.", "Research"),
    _ready("live_news_aggregator", "News search", "Searches the web for breaking news on a topic.", "Research"),
    _ready("social_trend_analyzer", "Trend search", "Searches the web for what is trending on a topic.", "Research"),
    _ready("osint_recon_tool", "Open-source search", "Use when the user asks to look up, research or find information about a person, company, organization or topic on the web: searches the open web about the subject.", "Research"),
    _ready("source_analyzer", "Source quality", "Rates how trustworthy a source domain is.", "Research"),
    _ready("stock_market_lookup", "Market quote", "Latest quote for tickers written in capitals (Finnhub, needs a free FINNHUB_API_KEY); otherwise a web search.", "Finance"),
    # ── Memory & knowledge (real) ────────────────────────────────────────────────────────────────────────────
    _ready("memory_retriever", "Memory recall", "Semantic recall over this agent's stored memories.", "Memory"),
    _ready("audit_memory_retriever", "Memory recall", "Semantic recall over this agent's stored memories.", "Memory"),
    _ready("knowledge_retriever", "Knowledge lookup", "Queries the shared knowledge base.", "Memory"),
    _ready("knowledge_writer", "Knowledge write", "Stores a claim in the shared knowledge base.", "Memory", kind=WRITE),
    # ── System & engineering (real) ──────────────────────────────────────────────────────────────────────────
    _ready("system_telemetry", "System telemetry", "Reads live CPU, memory and GPU readings.", "System"),
    _ready("system_health_audit", "Health audit", "Reads live CPU, memory and GPU readings.", "System"),
    _ready("node_health_checker", "Node health", "Reads live CPU, memory and GPU readings.", "System"),
    _ready("vram_quantization_analyzer", "GPU / VRAM check", "Use only when the request is about GPU, VRAM, CUDA, GPU memory or graphics hardware: reads live GPU and VRAM state and CUDA availability.", "System"),
    _ready("event_listener", "Event log", "Reads the most recent system events.", "System"),
    _ready("agent_search", "Agent lookup", "Use only for finding which registered specialist agent matches a request.", "System"),
    _ready("ast_code_sandbox", "Code sandbox", "Use when the user asks to run, execute or test Python code (code in a ``` block): runs it in an isolated sandbox with limits.", "Engineering", kind=WRITE),
    _ready("security_jail_checker", "Path jail check", "Checks that a path stays inside the allowed workspace.", "Security"),
    _ready("cipher_encryption_tool", "Hash", "Computes a SHA-256 hash of the input.", "Security"),
    _ready("db_schema_inspector", "Schema inspector", "Lists the application's database tables and columns.", "Engineering"),

    # ── Drafting & creative (the model writes, the tool validates and saves a real file) ─────────────────────────
    _ready("doc_gen", "Document writer", "Use whenever the user asks to write, draft or prepare a document, report, brief, memo, note or article: drafts it with the language model and saves it as a Markdown file.", "Documents", WRITE),
    _ready("technical_doc_gen", "Technical writer", "Use whenever the user asks for technical documentation, API docs, a README or a how-to guide: drafts it and saves it as a Markdown file.", "Documents", WRITE),
    _ready("press_release_gen", "Press release writer", "Use whenever the user asks for a press release or announcement: drafts it and saves it as a Markdown file.", "Documents", WRITE),
    _ready("architecture_blueprint_gen", "Architecture blueprint", "Drafts an architecture document and saves it as a Markdown file.", "Documents", WRITE),
    _ready("narrative_generator", "Story engine", "Plans a narrative (premise, characters, acts, opening scene) and saves it.", "Creative", WRITE),
    _ready("css_glassmorphic_gen", "Style generator", "Writes a CSS stylesheet from a description; rejects unsafe or broken CSS.", "Engineering", WRITE),
    _ready("visual_asset_synth", "Vector illustrator", "Use whenever the user asks to draw, sketch or illustrate something: draws an SVG illustration (sanitised: no scripts or external references). Not a photographic image.", "Creative", WRITE),
    _ready("audio_synth_engine", "Tone generator", "Generates a WAV file of tones, chords, sweeps or noise from frequencies and duration.", "Creative", WRITE),
    _ready("music_composition_synth", "Music composer", "Composes a short rule-based piece (chords + melody) as a MIDI file.", "Creative", WRITE),
    _ready("frequency_analyzer", "Frequency analyser", "Analyses a WAV file: dominant frequencies, spectral centroid, band energy, loudness.", "Creative"),
    _ready("image_metadata_analyzer", "Image inspector", "Reads an image file: size, format, EXIF and dominant colours.", "Creative"),

    # ── Engineering & security ───────────────────────────────────────────────────────────────────────────────────
    _ready("system_shell", "Shell (read-only)", "Runs one allow-listed read-only command inside the workspace, without a shell.", "Engineering"),
    _ready("test_runner", "Test runner", "Runs pytest on a project in the workspace and reports pytest's own counts.", "Engineering", WRITE,
           needs_approval=True, approval_prompt="Run the project's tests. This executes the project's code on this machine."),
    _ready("pipeline_executor", "Pipeline runner", "Runs the steps listed in veltrix.pipeline.json (python -m pytest/compileall/unittest only).", "Engineering", WRITE,
           needs_approval=True, approval_prompt="Run the build pipeline steps defined in the project. This executes the project's code."),
    _ready("code_review_tool", "Code review", "Static analysis of Python code: complexity, unused imports, risky patterns, syntax errors. Executes nothing.", "Engineering"),
    _ready("cyber_vulnerability_scanner", "Vulnerability scan", "Finds committed secrets and risky calls, and checks pinned Python packages against OSV.dev.", "Security"),
    _ready("api_mesh_inspector", "API inspector", "Lists this application's real HTTP and WebSocket routes.", "Engineering"),

    # ── Research & judgement (retrieval + model, checked against the evidence) ───────────────────────────────────
    _ready("fact_checker", "Fact checker", "Searches the web for a claim and reports whether the sources support it, with citations.", "Research"),
    _ready("contradiction_detector", "Contradiction finder", "Finds statements that cannot all be true (model judgement; indices verified).", "Research"),
    _ready("critical_evaluation_suite", "Red-team review", "Flags unsupported claims and logic gaps; every finding must quote the text.", "Research"),
    _ready("citation_manager", "Citations", "Fetches real pages and formats IEEE and APA citations from what they declare.", "Research"),
    _ready("ai_ethics_verifier", "Ethics review", "Flags harmful, deceptive, discriminatory or privacy-exposing wording; findings must quote the text.", "Safety"),
    _ready("bias_detector", "Bias review", "Flags stereotypes, one-sided framing and loaded language; findings must quote the text.", "Safety"),
    _ready("geopolitical_risk_analyzer", "Risk briefing", "Summarises risk factors from current news sources; every factor must cite sources.", "World"),
    _ready("knowledge_graph_query", "Knowledge graph", "Searches the knowledge graph stored in PostgreSQL: agents, departments, roles, capabilities, tools and the relations between them.", "Memory"),

    # ── Finance & planning (real arithmetic on the user's figures) ───────────────────────────────────────────────
    _ready("financial_portfolio_analyzer", "Portfolio analysis", "Prices holdings you list (US tickers), then reports value, weights and concentration.", "Finance"),
    _ready("wealth_budget_calculator", "Budget calculator", "Compares your income and expenses with a 50/30/20 plan.", "Finance"),
    _ready("audit_ledger_verifier", "Ledger check", "Verifies debits equal credits and flags empty, duplicate or negative rows.", "Finance"),
    _ready("okr_tracker", "OKR tracker", "Stores your objectives and key results and tracks progress.", "Strategy", WRITE),

    # ── Operations ───────────────────────────────────────────────────────────────────────────────────────────────
    _ready("task_dispatcher", "Task dispatcher", "Use whenever the user asks to create, add, queue or schedule a task or to-do: creates it in the task centre, optionally assigned to a named agent.", "Operations", WRITE),
    _ready("task_repair", "Task repair", "Use when the user asks to repair, retry or recover a failed or stuck task (it needs the TASK id): asks Phoenix to run its recovery strategy.", "Operations", WRITE),
    _ready("context_reset", "Context reset", "Use when the user asks to reset, clear or start over this conversation: clears its history and specialist sessions.", "Operations", DESTRUCTIVE,
           needs_approval=True, approval_prompt="Clear this conversation's memory (history, pending handoffs and specialist sessions). It cannot be undone."),
    _ready("agent_restart", "Agent restart", "Use when the user asks to restart, reboot or reset a specific specialist agent: ends its working session so it starts fresh.", "Operations", DESTRUCTIVE,
           needs_approval=True, approval_prompt="End the specialist's current working session in this conversation. It starts fresh on the next request."),
]

_unknown = set(TRIGGERS) - {s.name for s in _SPECS}
assert not _unknown, f"trigger rules for tools that do not exist: {sorted(_unknown)}"
_SPECS = [replace(s, triggers=tuple(TRIGGERS.get(s.name, ()))) for s in _SPECS]
TOOLS: Dict[str, ToolSpec] = {s.name: s for s in _SPECS}
assert len(TOOLS) == len(_SPECS), "duplicate tool name in registry"

_COMPILED: Dict[str, List["re.Pattern[str]"]] = {s.name: [re.compile(p, re.I) for p in s.triggers] for s in _SPECS}


_SECOND_REQUEST = re.compile(r"\b(?:and|then|also|plus)\s+(?:also\s+|then\s+)?(?:tell|show|give|check|read|what|how|run)\b", re.I)


def triggered_tools(message: str, available: Sequence[str]) -> List[str]:
    """Tools (among `available`) that the message unambiguously asks for, in the agent's own order."""
    text = message or ""
    chosen = [name for name in available if any(rx.search(text) for rx in _COMPILED.get(name, ()))]
    # "Create a task to monitor system health every night" describes a task; the words after "task to" are its description, not a
    # request to read the machine now. Only an explicit second request ("... and tell me the system health") keeps the other tools.
    if "task_dispatcher" in chosen and len(chosen) > 1 and not _SECOND_REQUEST.search(text):
        return ["task_dispatcher"]
    return chosen


def selector_description(name: str) -> str:
    """How a tool is described to the model that decides which tools to run: the registry's own text, never a copy."""
    spec = TOOLS.get(name)
    if spec is None:
        return "Not a registered tool; never select it."
    extra = []
    if spec.needs_approval:
        extra.append("Needs the user's approval before it runs.")
    if spec.status != READY:
        extra.append(f"Currently unavailable: {spec.reason}")
    return " ".join([spec.description, *extra])


def get_spec(name: str) -> Optional[ToolSpec]:
    return TOOLS.get(name)


def all_specs() -> List[ToolSpec]:
    return list(TOOLS.values())


def ready_tool_names() -> List[str]:
    return [s.name for s in _SPECS if s.status == READY]


def unavailable_tool_names() -> List[str]:
    return [s.name for s in _SPECS if s.status == UNAVAILABLE]
