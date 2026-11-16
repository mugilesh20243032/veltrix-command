import os
import re
import asyncio
import logging
import time
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone

from backend.app.events import run_events
from backend.app.tools.registry import TOOLS, READY, get_spec
from backend.app.tools.impl import _common
from backend.app.tools.impl._common import ToolBlocked, ToolNeedsInput, ToolUnavailable, report_progress  # noqa: F401  (re-exported)

logger = logging.getLogger(__name__)

# Handler status -> the status the UI shows.
_EVENT_STATUS = {
    "success": "ok", "ok": "ok", "executed": "ok", "completed": "ok", "no_memory": "ok",
    "degraded": "degraded", "partial_success": "degraded",
    "blocked": "blocked", "violation": "blocked", "security_violation": "blocked",
    "unavailable": "unavailable", "needs_input": "needs_input", "approval_required": "approval_required",
    "no_results": "ok",
    "error": "error",
}


def _short(text: Any, limit: int = 140) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def summarize_result(result: Dict[str, Any]) -> str:
    """One line describing what a tool actually returned, built only from fields it really set."""
    if not isinstance(result, dict):
        return ""
    status = result.get("status")
    if status == "unavailable":
        return _short(result.get("reason") or "Tool is not available yet.")
    if status == "error":
        return _short(result.get("error") or "Tool failed.")
    if status == "needs_input":
        return _short(result.get("message") or "More information is needed.")
    if status == "approval_required":
        return _short(result.get("approval_prompt") or "Waiting for your approval.")
    if result.get("verdict"):
        return _short(f"Verdict: {str(result['verdict']).replace('_', ' ')}")
    if isinstance(result.get("findings_count"), int):
        return f"{result['findings_count']} finding{'' if result['findings_count'] == 1 else 's'}"
    if isinstance(result.get("code_findings"), list):
        return f"{len(result['code_findings'])} code finding(s), {len(result.get('vulnerable_dependencies', []))} vulnerable package(s)"
    if isinstance(result.get("totals"), dict) and "files_reviewed" in result:
        return f"{result['files_reviewed']} file(s) reviewed, {sum(result['totals'].values())} finding(s)"
    if isinstance(result.get("counts"), dict) and result.get("outcome"):
        return _short(f"{result['outcome'].replace('_', ' ')}: " + ", ".join(f"{v} {k}" for k, v in result["counts"].items()))
    if isinstance(result.get("quotes"), list):
        return f"{len(result['quotes'])} quote(s)"
    if result.get("note") and status in ("degraded", "blocked"):
        return _short(result["note"])
    if result.get("reason") and status == "blocked":
        return _short(result["reason"])
    for key, noun in (("search_results", "result"), ("papers", "paper"), ("memories", "memory"),
                      ("results", "item")):
        value = result.get(key)
        if isinstance(value, list):
            return f"{len(value)} {noun}{'' if len(value) == 1 else 's'}"
    if isinstance(result.get("items_found"), int):
        return f"{result['items_found']} item{'' if result['items_found'] == 1 else 's'}"
    if result.get("file_created"):
        return f"Saved {result.get('filename', 'file')}"
    if isinstance(result.get("tables"), list):
        return f"{len(result['tables'])} tables"
    if result.get("recent_events_count") is not None:
        return f"{result['recent_events_count']} recent events"
    return ""


class ToolExecutor:
    """
    Runs the tools an agent declares. The registry (backend/app/tools/registry.py) is the only list of tools:
    a tool that is not ``ready`` is never executed and returns status ``unavailable`` with no invented data,
    and a tool name that is not in the registry is reported as unavailable too (never as a success).
    """
    def __init__(self):
        from backend.app.tools.impl import analysis, documents, engineering, finance, media, operations
        self.handlers = {
            # research & web
            "web_search": self._tool_web_search,
            "live_news_aggregator": self._tool_live_news_aggregator,
            "social_trend_analyzer": self._tool_social_trend_analyzer,
            "osint_recon_tool": self._tool_osint_recon_tool,
            "emerging_tech_scanner": self._tool_emerging_tech_scanner,
            "deep_search": self._tool_deep_search,
            "page_reader": self._tool_page_reader,
            "browser_automation": self._tool_browser_automation,
            "scraper": self._tool_browser_automation,
            "arxiv_paper_search": self._tool_arxiv_paper_search,
            "arxiv_search": self._tool_arxiv_paper_search,
            "source_analyzer": self._tool_source_analyzer,
            "fact_checker": analysis.fact_checker,
            "contradiction_detector": analysis.contradiction_detector,
            "critical_evaluation_suite": analysis.critical_evaluation_suite,
            "citation_manager": analysis.citation_manager,
            "ai_ethics_verifier": analysis.ai_ethics_verifier,
            "bias_detector": analysis.bias_detector,
            "geopolitical_risk_analyzer": analysis.geopolitical_risk_analyzer,
            # memory & knowledge
            "memory_retriever": self._tool_memory_retriever,
            "audit_memory_retriever": self._tool_audit_memory_retriever,
            "knowledge_retriever": self._tool_knowledge_retriever,
            "knowledge_writer": self._tool_knowledge_writer,
            "knowledge_graph_query": analysis.knowledge_graph_query,
            # system
            "system_health_audit": self._tool_system_telemetry,
            "system_telemetry": self._tool_system_telemetry,
            "node_health_checker": self._tool_system_telemetry,
            "vram_quantization_analyzer": self._tool_vram_quantization_analyzer,
            "event_listener": self._tool_event_listener,
            "agent_search": self._tool_agent_search,
            "security_jail_checker": self._tool_security_jail_checker,
            "cipher_encryption_tool": self._tool_cipher_encryption_tool,
            "db_schema_inspector": self._tool_db_schema_inspector,
            "ast_code_sandbox": self._tool_ast_code_sandbox,
            # engineering
            "system_shell": engineering.system_shell,
            "test_runner": engineering.test_runner,
            "pipeline_executor": engineering.pipeline_executor,
            "code_review_tool": engineering.code_review_tool,
            "cyber_vulnerability_scanner": engineering.cyber_vulnerability_scanner,
            "api_mesh_inspector": engineering.api_mesh_inspector,
            # drafting & creative
            "doc_gen": documents.draft_document,
            "technical_doc_gen": documents.draft_document,
            "press_release_gen": documents.draft_document,
            "architecture_blueprint_gen": documents.draft_document,
            "narrative_generator": documents.draft_document,
            "css_glassmorphic_gen": documents.generate_css,
            "visual_asset_synth": documents.generate_svg,
            "audio_synth_engine": media.audio_synth_engine,
            "music_composition_synth": media.music_composition_synth,
            "frequency_analyzer": media.frequency_analyzer,
            "image_metadata_analyzer": media.image_metadata_analyzer,
            # finance & planning
            "stock_market_lookup": finance.stock_market_lookup,
            "financial_portfolio_analyzer": finance.financial_portfolio_analyzer,
            "wealth_budget_calculator": finance.wealth_budget_calculator,
            "audit_ledger_verifier": finance.audit_ledger_verifier,
            "okr_tracker": operations.okr_tracker,
            # operations
            "task_dispatcher": operations.task_dispatcher,
            "task_repair": operations.task_repair,
            "context_reset": operations.context_reset,
            "agent_restart": operations.agent_restart,
        }

    # ── dispatch ─────────────────────────────────────────────────────────────────────────────────────────────

    async def execute_agent_tools(self, agent_key: str, tools: List[str], task_input: str) -> Dict[str, Any]:
        """Runs the given tools in order and returns {tool_name: result}. Emits run events for each call."""
        results: Dict[str, Any] = {}
        for index, tool_name in enumerate(tools):
            results[tool_name] = await self._run_one(agent_key, tool_name, task_input, index)
        return results

    async def _run_one(self, agent_key: str, tool_name: str, task_input: str, index: int) -> Dict[str, Any]:
        spec = get_spec(tool_name)
        call_id = f"{tool_name}-{index}-{int(time.time() * 1000) % 10_000_000}"
        label = spec.label if spec else tool_name
        run_events.emit("tool.started", call_id=call_id, tool=tool_name, label=label, agent=agent_key,
                        kind=spec.kind if spec else "read", input_summary=_short(task_input, 120))
        started = time.monotonic()

        handler = self.handlers.get(tool_name)
        ctx = run_events.current_run()
        if spec is None or spec.status != READY or handler is None:
            result = self._unavailable_result(tool_name, spec.reason if spec else "This tool is not registered.")
        elif spec.needs_approval and tool_name not in (ctx.approved if ctx else frozenset()):
            result = self._approval_result(spec, task_input)
            run_events.emit("approval.requested", call_id=call_id, tool=tool_name, label=label, agent=agent_key,
                            kind=spec.kind, prompt=spec.approval_prompt, input_summary=_short(task_input, 160))
        else:
            token = _common._current_call.set({"call_id": call_id, "tool": tool_name})
            try:
                logger.info(f"[{agent_key.upper()}] Executing tool: {tool_name}")
                result = await handler(agent_key, tool_name, task_input)
            except ToolNeedsInput as e:
                result = {"status": "needs_input", "tool": tool_name, "message": str(e),
                          "note": f"The '{tool_name}' tool did not run because it needs more information from the user: {e}"}
            except ToolBlocked as e:
                result = {"status": "blocked", "tool": tool_name, "reason": str(e),
                          "note": f"The '{tool_name}' tool refused this request: {e}"}
            except ToolUnavailable as e:
                result = self._unavailable_result(tool_name, str(e))
            except Exception as e:
                logger.error(f"[{agent_key.upper()}] Tool execution error ({tool_name}): {e}")
                result = {"status": "error", "tool": tool_name, "error": str(e)}
            finally:
                _common._current_call.reset(token)

        run_events.emit("tool.finished", call_id=call_id, tool=tool_name, label=label, agent=agent_key,
                        status=_EVENT_STATUS.get(str(result.get("status")), "ok"),
                        duration_ms=int((time.monotonic() - started) * 1000), summary=summarize_result(result))
        return result

    @staticmethod
    def _approval_result(spec, task_input: str) -> Dict[str, Any]:
        return {
            "status": "approval_required", "tool": spec.name, "approval_prompt": spec.approval_prompt,
            "preview": f"{spec.label}: {_short(task_input, 160)}",
            "note": f"The '{spec.name}' tool has NOT run: it needs the user's explicit approval first. Tell the user "
                    f"what it will do ({spec.approval_prompt}) and that they can approve it. Do not claim it ran.",
        }

    @staticmethod
    def _unavailable_result(tool_name: str, reason: str) -> Dict[str, Any]:
        return {
            "status": "unavailable",
            "unavailable": True,
            "tool": tool_name,
            "reason": reason,
            "note": f"The '{tool_name}' tool is not available. No check was performed and no data was produced. "
                    "Do not present anything as the output of this tool; tell the user it is unavailable.",
        }

    # ── real handlers ────────────────────────────────────────────────────────────────────────────────────────

    async def _tool_web_search(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.services.search_service import global_search_service
        report_progress("Searching the web")
        try:
            results = await global_search_service.multi_query_search(query, max_results_per_query=4)
            if not results:
                return {"status": "no_results", "tool": tool_name, "query": query, "results_count": 0, "search_results": [],
                        "note": "The web search found NO results. Tell the user no sources were found. Do not answer as if you had "
                                "looked something up, and do not present anything from memory as current information."}
            return {"status": "success", "tool": tool_name, "query": query, "multi_query_executed": True,
                    "results_count": len(results), "search_results": results}
        except Exception as e:
            logger.error(f"[TOOL EXECUTOR] Multi-query web search error for '{query}': {e}")
            return {"status": "partial_success", "tool": tool_name, "query": query, "results_count": 0,
                    "search_results": [], "error": str(e)}

    async def _tool_live_news_aggregator(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        return await self._tool_web_search(agent_key, tool_name, f"breaking news {query}")

    async def _tool_social_trend_analyzer(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        return await self._tool_web_search(agent_key, tool_name, f"trending topics {query}")

    async def _tool_osint_recon_tool(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        return await self._tool_web_search(agent_key, tool_name, query)

    async def _tool_emerging_tech_scanner(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        return await self._tool_web_search(agent_key, tool_name, f"latest breakthroughs {query}")

    async def _tool_browser_automation(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.services.browser_service import global_browser_service
        url = self._url_in(query)
        report_progress("Opening the page")
        _common.assert_public_url(url)
        res = await global_browser_service.extract_page_text(url)
        return {"status": "success", "tool": tool_name, "url": url, "extraction": res}

    async def _tool_page_reader(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.services.browser_service import global_browser_service
        url = self._url_in(query)
        report_progress("Reading the page")
        _common.assert_public_url(url)
        res = await global_browser_service.extract_page_text(url)
        content_preview = res.get("extracted_text", "")[:1500] if isinstance(res, dict) else str(res)[:1500]
        return {"status": "success", "tool": tool_name, "url": url, "content": content_preview}

    @staticmethod
    def _url_in(query: str) -> str:
        """The web address a sentence refers to ('Read https://example.org and summarise' -> the URL), or ask for one."""
        urls = _common.find_urls(query)
        if urls:
            return urls[0]
        bare = query.strip()
        if re.fullmatch(r"[\w.-]+\.[a-z]{2,}(/\S*)?", bare, re.I):
            return bare
        raise ToolNeedsInput("Give me the web address (a full link such as https://example.org) of the page to open.")

    async def _tool_arxiv_paper_search(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.services.academic_service import global_academic_service
        report_progress("Searching academic papers")
        papers = await asyncio.to_thread(global_academic_service.search_academic, query, 5)
        if not papers:
            return {"status": "no_results", "tool": tool_name, "query": query, "papers": [],
                    "note": "No papers were found for this topic. Tell the user nothing was found; do not invent papers or authors."}
        return {"status": "success", "tool": tool_name, "query": query, "papers": papers}

    async def _tool_deep_search(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.research.engine import global_research_engine
        from backend.app.main import get_db_session
        report_progress("Gathering and comparing sources")
        with get_db_session() as session:
            res = await global_research_engine.run_deep_research(session, query, originating_agent=agent_key)
            return {"status": "success", "tool": tool_name, "data": res}

    async def _tool_source_analyzer(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.research.engine import global_research_engine
        quality = global_research_engine.classify_source_quality(query)
        return {"status": "success", "tool": tool_name, "source": query, "quality_level": quality}

    async def _tool_memory_retriever(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        """Semantic recall over this agent's stored memories. Returns memories only for a genuine
        semantic match; a recency fallback is not relevance, so it is reported as degraded."""
        from backend.app.memory.manager import global_memory_manager

        def _search():
            from backend.app.main import get_db_session
            with get_db_session() as session:
                from backend.app.events import run_events
                ctx = run_events.current_run()
                rows = global_memory_manager.search_memories(session, agent_key, query, limit=5, user_id=ctx.user_id if ctx else "local")
                return global_memory_manager.last_search_mode, [
                    {"content": r.content, "type": r.memory_type, "recorded_at": r.created_at.isoformat()}
                    for r in rows
                ]

        report_progress("Searching memory")
        try:
            mode, memories = await asyncio.to_thread(_search)
        except Exception as exc:
            return {"status": "degraded", "tool": tool_name, "agent": agent_key, "query": query,
                    "memories": [], "error": str(exc)}
        if mode != "semantic":
            return {"status": "degraded", "tool": tool_name, "agent": agent_key, "query": query, "memories": [],
                    "note": "Semantic memory search is unavailable (no embeddings or vector store)."}
        return {"status": "success" if memories else "no_memory", "tool": tool_name, "agent": agent_key,
                "query": query, "search_mode": mode, "memories": memories}

    async def _tool_audit_memory_retriever(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        return await self._tool_memory_retriever(agent_key, tool_name, query)

    async def _tool_knowledge_retriever(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.knowledge.manager import global_knowledge_manager
        from backend.app.main import get_db_session
        with get_db_session() as session:
            items = global_knowledge_manager.query_knowledge(session, query)
            return {"status": "success", "tool": tool_name, "items_found": len(items), "results": [i.model_dump() for i in items]}

    async def _tool_knowledge_writer(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.knowledge.manager import global_knowledge_manager
        from backend.app.main import get_db_session
        with get_db_session() as session:
            item = global_knowledge_manager.add_knowledge_item(session, title=f"Knowledge Write: {query[:30]}", claim=query, content=query, originating_agent=agent_key)
            return {"status": "success", "tool": tool_name, "id": item.id}

    async def _tool_agent_search(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.agents.registry import global_agent_registry
        from backend.app.agents.hybrid_router import global_hybrid_router as router
        match = global_agent_registry.find_agent_by_routing_keyword(query)
        # The agents that really fit the request, ranked by the router's own scoring. Maya answers "who can help with X?"
        # from this list and nothing else.
        signals = router._extract_task_signals(query)
        scores = router._calculate_candidate_scores(query, signals, router._structural_scores(signals["tokens"]), router._text_scores(query))
        ranked = sorted(((k, v) for k, v in scores.items() if v > 0), key=lambda kv: -kv[1])
        keep = [k for k, v in ranked if v >= max(0.25, ranked[0][1] * 0.6)][:5] if ranked else []
        if match and match != "maya" and match not in keep:
            keep.insert(0, match)
        matches = []
        for key in keep:
            d = global_agent_registry.get_agent_definition(key) or {}
            matches.append({"agent_key": key, "name": d.get("name", key.capitalize()), "role": d.get("role", ""),
                            "department": d.get("department", ""), "score": round(scores.get(key, 0.0), 2)})
        return {"status": "success" if matches else "no_results", "tool": tool_name, "query": query, "matched_agent": match,
                "matches": matches, "total_registered_agents": len(global_agent_registry.definitions)}

    async def _tool_event_listener(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.events import run_events
        ctx = run_events.current_run()
        if ctx is not None and not ctx.is_admin:
            # The platform event log mixes every user's activity (task titles and so on) and has no owner column.
            raise ToolBlocked("The platform event log is only visible to the platform owner. Your own activity is in the run history.")
        from backend.app.events.bus import global_event_bus
        history = [e.dict() for e in global_event_bus.history[-5:]]
        return {"status": "success", "tool": tool_name, "recent_events_count": len(history), "recent_events": history}

    async def _tool_system_telemetry(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.services.llm_provider import global_llm_provider
        report_progress("Reading system telemetry")
        return {"status": "success", "tool": tool_name, "telemetry": global_llm_provider.get_telemetry()}

    async def _tool_vram_quantization_analyzer(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.services.llm_provider import global_llm_provider
        report_progress("Reading GPU state")
        telemetry = global_llm_provider.get_telemetry()
        gpu_stat = telemetry.get("gpu") or {}
        cuda_avail = False
        try:
            import torch
            cuda_avail = torch.cuda.is_available()
        except Exception:
            pass
        if isinstance(gpu_stat, dict):
            gpu_stat["cuda_available"] = cuda_avail
        return {"status": "success", "tool": tool_name, "executed": True, "source": "NVML",
                "timestamp": datetime.now(timezone.utc).isoformat(), "vram_status": gpu_stat,
                "cuda_available": cuda_avail}

    async def _tool_ast_code_sandbox(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.security.sandbox_manager import global_sandbox_manager
        code = _common.extract_python(query)
        report_progress("Running code in the sandbox")
        res = await global_sandbox_manager.execute_python_code(code)
        return {"status": "success", "tool": tool_name, "sandbox_execution": res}

    async def _tool_security_jail_checker(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.security.sandbox import global_security_sandbox
        target = _common.extract_path_candidate(query)
        if not target:
            raise ToolNeedsInput("Tell me which path to check, for example ../notes.txt or /etc/passwd.")
        try:
            jailed = global_security_sandbox.validate_path_jail(target, workspace=_common.workspace_dir())
            return {"status": "success", "tool": tool_name, "path": target, "jailed_path": jailed, "contained": True}
        except Exception as e:
            return {"status": "violation", "tool": tool_name, "path": target, "error": str(e), "contained": False}

    async def _tool_cipher_encryption_tool(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        import hashlib
        return {"status": "success", "tool": tool_name, "algorithm": "SHA-256",
                "hash": hashlib.sha256(query.encode("utf-8")).hexdigest()}

    async def _tool_db_schema_inspector(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        """Lists the real tables and columns from the application's model metadata."""
        from sqlmodel import SQLModel
        import backend.app.models.entities  # noqa: F401  (registers the tables on SQLModel.metadata)
        tables = {
            name: [{"name": c.name, "type": str(c.type), "nullable": c.nullable, "primary_key": c.primary_key}
                   for c in table.columns]
            for name, table in sorted(SQLModel.metadata.tables.items())
            if name != "users"  # never describe the credentials table to an agent
        }
        return {"status": "success", "tool": tool_name, "tables": list(tables), "columns": tables}


global_tool_executor = ToolExecutor()

# Every ready tool must have a handler; checked at import so a mismatch fails loudly in tests and at startup.
_missing = [n for n, s in TOOLS.items() if s.status == READY and n not in global_tool_executor.handlers]
assert not _missing, f"ready tools without a handler: {_missing}"
