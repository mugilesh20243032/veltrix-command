"""
The single declaration of every tool an agent can use.

A tool is either ``ready`` (a real implementation exists and produces real output) or ``unavailable`` (there is
no honest implementation yet). Unavailable tools are never executed and never return invented data; they say so.
When a tool gets a real implementation, flip its status here and add a test. The agent roster, the API catalog
and the UI all read from this registry, so nothing else lists tools.
"""
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional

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

    def public(self) -> dict:
        return asdict(self)


def _ready(name, label, description, category, kind=READ, needs_approval=False) -> ToolSpec:
    return ToolSpec(name, label, description, category, kind, READY, "", needs_approval)


def _off(name, label, description, category, reason, kind=READ) -> ToolSpec:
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
    _ready("osint_recon_tool", "Open-source search", "Searches the open web about a subject.", "Research"),
    _ready("source_analyzer", "Source quality", "Rates how trustworthy a source domain is.", "Research"),
    _ready("stock_market_lookup", "Market search", "Searches the web for a ticker's price and metrics (search snippets, not a market data feed).", "Finance"),
    # ── Memory & knowledge (real) ────────────────────────────────────────────────────────────────────────────
    _ready("memory_retriever", "Memory recall", "Semantic recall over this agent's stored memories.", "Memory"),
    _ready("audit_memory_retriever", "Memory recall", "Semantic recall over this agent's stored memories.", "Memory"),
    _ready("knowledge_retriever", "Knowledge lookup", "Queries the shared knowledge base.", "Memory"),
    _ready("knowledge_writer", "Knowledge write", "Stores a claim in the shared knowledge base.", "Memory", kind=WRITE),
    # ── System & engineering (real) ──────────────────────────────────────────────────────────────────────────
    _ready("system_telemetry", "System telemetry", "Reads live CPU, memory and GPU readings.", "System"),
    _ready("system_health_audit", "Health audit", "Reads live CPU, memory and GPU readings.", "System"),
    _ready("node_health_checker", "Node health", "Reads live CPU, memory and GPU readings.", "System"),
    _ready("vram_quantization_analyzer", "GPU / VRAM check", "Reads live GPU and VRAM state and CUDA availability.", "System"),
    _ready("event_listener", "Event log", "Reads the most recent system events.", "System"),
    _ready("agent_search", "Agent lookup", "Finds the agent whose routing keywords match a request.", "System"),
    _ready("ast_code_sandbox", "Code sandbox", "Runs Python in an isolated sandbox with limits.", "Engineering", kind=WRITE),
    _ready("security_jail_checker", "Path jail check", "Checks that a path stays inside the allowed workspace.", "Security"),
    _ready("cipher_encryption_tool", "Hash", "Computes a SHA-256 hash of the input.", "Security"),
    _ready("db_schema_inspector", "Schema inspector", "Lists the application's database tables and columns.", "Engineering"),

    # ── Unavailable: no honest implementation yet ────────────────────────────────────────────────────────────
    _off("doc_gen", "Document writer", "Drafts a document and saves it as a file.", "Documents",
         "Needs real drafting from the model plus a file writer; the old version only saved the prompt.", WRITE),
    _off("technical_doc_gen", "Technical writer", "Drafts technical documentation.", "Documents",
         "Same as the document writer.", WRITE),
    _off("press_release_gen", "Press release writer", "Drafts a press release.", "Documents",
         "Same as the document writer.", WRITE),
    _off("architecture_blueprint_gen", "Architecture blueprint", "Drafts an architecture document.", "Documents",
         "Same as the document writer.", WRITE),
    _off("visual_asset_synth", "Image generator", "Creates an image.", "Creative",
         "No image generation backend is configured.", WRITE),
    _off("audio_synth_engine", "Audio synthesiser", "Generates audio.", "Creative", "No audio synthesis backend.", WRITE),
    _off("music_composition_synth", "Music composer", "Composes music.", "Creative", "No composition backend."),
    _off("frequency_analyzer", "Frequency analyser", "Analyses an audio file's spectrum.", "Creative",
         "Needs an audio file input and an FFT implementation."),
    _off("narrative_generator", "Story engine", "Plans a narrative.", "Creative", "Needs real generation, not a template."),
    _off("image_metadata_analyzer", "Image inspector", "Reads image properties.", "Creative", "Needs an image file input."),
    _off("system_shell", "Shell", "Runs a shell command in a sandbox.", "Engineering",
         "Commands are only validated, never executed; needs a sandboxed runner and an approval step.", DESTRUCTIVE),
    _off("pipeline_executor", "Pipeline runner", "Runs a build pipeline.", "Engineering", "No pipeline backend.", DESTRUCTIVE),
    _off("test_runner", "Test runner", "Runs a project's tests and reports results.", "Engineering",
         "Needs a sandboxed runner for a user-selected project."),
    _off("code_review_tool", "Code review", "Reviews code with static analysis.", "Engineering",
         "Needs static analysis tooling (ruff, bandit) wired in."),
    _off("cyber_vulnerability_scanner", "Vulnerability scan", "Scans dependencies and code for known issues.", "Security",
         "Needs pip-audit / bandit wired in."),
    _off("css_glassmorphic_gen", "Style generator", "Generates CSS.", "Engineering", "Needs real generation."),
    _off("api_mesh_inspector", "API inspector", "Lists the API routes and their health.", "Engineering",
         "Previously returned only a fixed label."),
    _off("task_dispatcher", "Task dispatcher", "Queues a task for an agent.", "Operations",
         "Not connected to the task queue.", WRITE),
    _off("task_repair", "Task repair", "Starts a recovery for a failed task.", "Operations",
         "Not connected to the recovery engine.", WRITE),
    _off("context_reset", "Context reset", "Resets an agent's working context.", "Operations",
         "No context reset exists.", DESTRUCTIVE),
    _off("agent_restart", "Agent restart", "Restarts an agent.", "Operations", "No restart exists.", DESTRUCTIVE),
    _off("knowledge_graph_query", "Knowledge graph", "Queries the knowledge graph.", "Memory",
         "Graph store is not queried by this tool yet."),
    _off("citation_manager", "Citations", "Formats citations from verified sources.", "Research",
         "Needs real source records."),
    _off("fact_checker", "Fact checker", "Checks a claim against retrieved sources.", "Research",
         "Needs retrieval plus a comparison step; the old version always answered VERIFIED."),
    _off("contradiction_detector", "Contradiction finder", "Finds conflicts between sources.", "Research",
         "Needs a real comparison step."),
    _off("critical_evaluation_suite", "Red-team review", "Stress-tests an answer.", "Research", "Needs a real evaluation step."),
    _off("ai_ethics_verifier", "Ethics check", "Checks content against a safety policy.", "Safety", "Needs a real classifier."),
    _off("bias_detector", "Bias check", "Checks text for bias.", "Safety", "Needs a real classifier."),
    _off("financial_portfolio_analyzer", "Portfolio analysis", "Analyses a portfolio.", "Finance",
         "Needs holdings input and a market data source."),
    _off("wealth_budget_calculator", "Budget calculator", "Plans a budget from the user's figures.", "Finance",
         "Needs user figures and real arithmetic."),
    _off("audit_ledger_verifier", "Ledger audit", "Verifies a ledger.", "Finance", "Needs a ledger input."),
    _off("okr_tracker", "OKR tracker", "Tracks goals and progress.", "Strategy", "Needs stored goals per user."),
    _off("geopolitical_risk_analyzer", "Risk analysis", "Assesses geopolitical risk.", "World",
         "Needs real sources; the old version always answered LOW."),
]

TOOLS: Dict[str, ToolSpec] = {s.name: s for s in _SPECS}
assert len(TOOLS) == len(_SPECS), "duplicate tool name in registry"


def get_spec(name: str) -> Optional[ToolSpec]:
    return TOOLS.get(name)


def all_specs() -> List[ToolSpec]:
    return list(TOOLS.values())


def ready_tool_names() -> List[str]:
    return [s.name for s in _SPECS if s.status == READY]


def unavailable_tool_names() -> List[str]:
    return [s.name for s in _SPECS if s.status == UNAVAILABLE]
