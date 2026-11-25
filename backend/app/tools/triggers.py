"""
Trigger rules: phrasings that unambiguously mean "use this tool".

A small language model is good at fuzzy requests and unreliable at explicit commands: asked to "Run ls in the workspace" it
will sometimes describe running it in its plan and still return an empty tool list. For requests that match one of these
patterns the tool is chosen by rule; everything else is still decided by the model from the tool descriptions.

Rules are matched case-insensitively against the user's message and only ever select a tool the agent actually has. Keep
them specific: a pattern that is too broad would run tools on ordinary conversation (tests/test_tool_triggers.py checks
that greetings and the suites' no-tool prompts trigger nothing).
"""
from typing import Dict, Tuple

TRIGGERS: Dict[str, Tuple[str, ...]] = {
    # engineering & security
    "system_shell": (r"\b(?:run|execute)\s+(?:the\s+)?(?:ls|cat|head|tail|wc|grep|stat|pwd|date|whoami|uname|df|free|uptime|git)\b", r"^\s*\$\s*\w+"),
    "test_runner": (r"\b(?:run|execute)\b[^.?!]{0,30}\btests?\b",),
    "pipeline_executor": (r"\b(?:run|execute)\b[^.?!]{0,30}\bpipeline\b",),
    "code_review_tool": (r"\breview\b[^.?!]{0,40}\b(?:code|python|script|\.py|folder|directory|repo|project)\b", r"\bcode\s+review\b"),
    "cyber_vulnerability_scanner": (r"\b(?:scan|audit|check)\b[^.?!]{0,50}\b(?:secrets?|vulnerabilit\w+|dependenc\w+|cves?)\b",),
    "security_jail_checker": (r"\binside the workspace\b|\bworkspace jail\b",),
    "api_mesh_inspector": (r"\bapi routes?\b|\broutes? of (?:this|the) system\b",),
    "db_schema_inspector": (r"\bdatabase tables?\b|\bdb schema\b|\bshow\b[^.?!]{0,20}\bschema\b",),
    "css_glassmorphic_gen": (r"\bcss\b",),
    "architecture_blueprint_gen": (r"\barchitecture\b[^.?!]{0,30}\b(?:blueprint|document|design)\b",),
    # planning, goals, operations
    "okr_tracker": (r"\b(?:add|new|create|set)\s+(?:an?\s+)?(?:objective|okr|goal)\b",
                    r"\bupdate\s+(?:objective|okr|goal)\s+\d+",
                    r"\b(?:show|list|view|display)\s+(?:me\s+)?(?:my\s+|the\s+)?(?:goals|objectives|okrs)\b"),
    "task_dispatcher": (r"\b(?:create|add|make|queue|schedule|set\s*up|open|log|file)\s+(?:a\s+|an\s+|the\s+|new\s+|another\s+)*(?:new\s+)?(?:task|to-?do|ticket)\b",
                        r"\bnew\s+task\b|\bremind\s+me\s+to\b"),
    "task_repair": (r"\b(?:repair|recover|retry)\b[^.?!]{0,30}\btask\b",),
    "context_reset": (r"\b(?:reset|clear)\b[^.?!]{0,30}\b(?:context|conversation|history)\b",),
    "agent_restart": (r"\brestart\b[^.?!]{0,30}\b(?:session|agent)\b",),
    # Atlas's whole job is reading the machine, so any question about its load, memory, GPU, temperature or health reads it live.
    # Without this the model sometimes skipped the tool and answered from earlier numbers in the chat (inventing "a minute ago").
    "system_telemetry": (r"\bsystem health\b|\bhow (?:is|healthy is) the system\b",
                         # (a bare definition question - "What is VRAM?", "What does GPU mean?" - is a concept, not a request to read the machine)
                         r"(?s)^(?!\s*(?:what\s+(?:is|are|does)|explain|define)\s+(?:a\s+|an\s+|the\s+)?(?:cpu|ram|vram|gpu|cuda|telemetry)"
                         r"(?:\s+(?:mean|stand\s+for))?\s*[?.!]?\s*$)(?=.*\b(?:cpu|ram|vram|gpu|temperature|utili[sz]ation|telemetry)\b)",
                         r"\b(?:health|status|load)\s+of\s+the\s+(?:system|node|machine|server)\b|\b(?:node|machine|server)\s+status\b",
                         r"\bis\s+(?:anything|something)\s+wrong\b|\bone-?line\s+status\b|\b(?:minute|moment|hour)s?\s+ago\b"),
    "system_health_audit": (r"\bsystem health\b|\bhow healthy is the system\b",),
    "event_listener": (r"\b(?:recent|latest|last(?:\s+\d+|\s+few)?)\s+(?:system\s+)?(?:events|logs?)\b|\bsystem\s+events\b|\bwhat\s+(?:events\s+)?happened\b",),
    "memory_retriever": (r"\bdo you remember\b|\bwhat did we (?:discuss|say|talk)\b|\bremind me what\b",),
    "knowledge_graph_query": (r"\bknowledge graph\b",),
    # finance
    "audit_ledger_verifier": (r"\bledger\b",),
    "wealth_budget_calculator": (r"\bbudget\b",),
    "financial_portfolio_analyzer": (r"\bportfolio\b",),
    "stock_market_lookup": (r"\btrading at\b|\bstock price\b|\bshare price\b|\bquote for\b",),
    # judgement & research
    "fact_checker": (r"\bfact[- ]?check",),
    "contradiction_detector": (r"\bcontradiction",),
    "critical_evaluation_suite": (r"\bcritique\b|\bred[- ]team\b",),
    "bias_detector": (r"\bbias(?:ed)?\b",),
    "ai_ethics_verifier": (r"\bethic",),
    "citation_manager": (r"\bcite\b|\bcitations?\b",),
    "geopolitical_risk_analyzer": (r"\bgeopolitical\b",),
    "arxiv_paper_search": (r"\barxiv\b|\bresearch papers?\b|\bpapers? (?:on|about)\b",),
    "live_news_aggregator": (r"\b(?:latest|breaking|recent)\s+news\b|\bnews (?:about|on)\b",),
    "social_trend_analyzer": (r"\btrending\b|\bsocial media\b",),
    "emerging_tech_scanner": (r"\bbreakthroughs?\b",),
    "browser_automation": (r"\b(?:read|open|scrape|visit|summari[sz]e)\b[^.?!]{0,30}https?://",),
    # creative
    "music_composition_synth": (r"\bcompose\b",),
    "audio_synth_engine": (r"\b\d+\s*hz\b",),
    "frequency_analyzer": (r"\banaly[sz]e\b[^.?!]{0,20}\.wav\b",),
    "image_metadata_analyzer": (r"\binspect\b[^.?!]{0,30}\.(?:png|jpe?g|gif|webp|bmp|tiff)\b|\binspect\b[^.?!]{0,20}\b(?:photo|image|picture)\b",),
    "visual_asset_synth": (r"\b(?:draw|sketch|illustrate)\b",),
    "narrative_generator": (r"\bplan\b[^.?!]{0,20}\bstory\b",),
    "doc_gen": (r"\b(?:draft|write|prepare)\b[^.?!]{0,40}\b(?:document|briefing|report|memo|brief|note|article|press release)\b",),
    "technical_doc_gen": (r"\btechnical documentation\b|\bapi documentation\b|\breadme\b",),
}
