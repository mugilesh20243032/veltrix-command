import os
import asyncio
import contextvars
import logging
import time
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone

from backend.app.events import run_events
from backend.app.tools.registry import TOOLS, READY, get_spec

logger = logging.getLogger(__name__)

# The tool call currently executing in this task, so a handler can report progress without knowing its own id.
_current_call: contextvars.ContextVar[Optional[Dict[str, str]]] = contextvars.ContextVar("veltrix_tool_call", default=None)


def report_progress(message: str, step: Optional[int] = None, total: Optional[int] = None) -> None:
    """Called from inside a tool handler to tell the UI what it is doing. No-op outside a run."""
    call = _current_call.get()
    if call:
        run_events.emit("tool.progress", call_id=call["call_id"], tool=call["tool"], message=message,
                        step=step, total=total)


# Handler status -> the status the UI shows.
_EVENT_STATUS = {
    "success": "ok", "ok": "ok", "executed": "ok", "completed": "ok", "no_memory": "ok",
    "degraded": "degraded", "partial_success": "degraded",
    "blocked": "blocked", "violation": "blocked", "security_violation": "blocked",
    "unavailable": "unavailable",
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
        self.handlers = {
            "agent_search": self._tool_agent_search,
            "memory_retriever": self._tool_memory_retriever,
            "audit_memory_retriever": self._tool_audit_memory_retriever,
            "system_health_audit": self._tool_system_telemetry,
            "system_telemetry": self._tool_system_telemetry,
            "node_health_checker": self._tool_system_telemetry,
            "event_listener": self._tool_event_listener,
            "ast_code_sandbox": self._tool_ast_code_sandbox,
            "db_schema_inspector": self._tool_db_schema_inspector,
            "vram_quantization_analyzer": self._tool_vram_quantization_analyzer,
            "security_jail_checker": self._tool_security_jail_checker,
            "cipher_encryption_tool": self._tool_cipher_encryption_tool,
            "stock_market_lookup": self._tool_stock_market_lookup,
            "arxiv_paper_search": self._tool_arxiv_paper_search,
            "arxiv_search": self._tool_arxiv_paper_search,
            "emerging_tech_scanner": self._tool_emerging_tech_scanner,
            "deep_search": self._tool_deep_search,
            "page_reader": self._tool_page_reader,
            "browser_automation": self._tool_browser_automation,
            "scraper": self._tool_browser_automation,
            "source_analyzer": self._tool_source_analyzer,
            "knowledge_retriever": self._tool_knowledge_retriever,
            "knowledge_writer": self._tool_knowledge_writer,
            "web_search": self._tool_web_search,
            "live_news_aggregator": self._tool_live_news_aggregator,
            "social_trend_analyzer": self._tool_social_trend_analyzer,
            "osint_recon_tool": self._tool_osint_recon_tool,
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
        if spec is None or spec.status != READY or handler is None:
            result = self._unavailable_result(tool_name, spec.reason if spec else "This tool is not registered.")
        else:
            token = _current_call.set({"call_id": call_id, "tool": tool_name})
            try:
                logger.info(f"[{agent_key.upper()}] Executing tool: {tool_name}")
                result = await handler(agent_key, tool_name, task_input)
            except Exception as e:
                logger.error(f"[{agent_key.upper()}] Tool execution error ({tool_name}): {e}")
                result = {"status": "error", "tool": tool_name, "error": str(e)}
            finally:
                _current_call.reset(token)

        run_events.emit("tool.finished", call_id=call_id, tool=tool_name, label=label, agent=agent_key,
                        status=_EVENT_STATUS.get(str(result.get("status")), "ok"),
                        duration_ms=int((time.monotonic() - started) * 1000), summary=summarize_result(result))
        return result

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
        report_progress("Opening the page")
        res = await global_browser_service.extract_page_text(query)
        return {"status": "success", "tool": tool_name, "url": query, "extraction": res}

    async def _tool_page_reader(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.services.browser_service import global_browser_service
        report_progress("Reading the page")
        res = await global_browser_service.extract_page_text(query)
        content_preview = res.get("extracted_text", "")[:1500] if isinstance(res, dict) else str(res)[:1500]
        return {"status": "success", "tool": tool_name, "url": query, "content": content_preview}

    async def _tool_arxiv_paper_search(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.services.academic_service import global_academic_service
        report_progress("Searching academic papers")
        papers = global_academic_service.search_academic(query, max_results=5)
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

    async def _tool_stock_market_lookup(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from modules.search_module import SearchModule
        report_progress("Searching for market data")
        result_json = SearchModule().search(f"{query} stock price market cap financial metrics")
        return {"status": "success", "tool": tool_name, "ticker_query": query, "source": "web search snippets",
                "market_signals": result_json[:500]}

    async def _tool_memory_retriever(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        """Semantic recall over this agent's stored memories. Returns memories only for a genuine
        semantic match; a recency fallback is not relevance, so it is reported as degraded."""
        from backend.app.memory.manager import global_memory_manager

        def _search():
            from backend.app.main import get_db_session
            with get_db_session() as session:
                rows = global_memory_manager.search_memories(session, agent_key, query, limit=5)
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
        match = global_agent_registry.find_agent_by_routing_keyword(query)
        return {"status": "success", "tool": tool_name, "query": query, "matched_agent": match,
                "total_registered_agents": len(global_agent_registry.definitions)}

    async def _tool_event_listener(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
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
        report_progress("Running code in the sandbox")
        res = await global_sandbox_manager.execute_python_code(query)
        return {"status": "success", "tool": tool_name, "sandbox_execution": res}

    async def _tool_security_jail_checker(self, agent_key: str, tool_name: str, query: str) -> Dict[str, Any]:
        from backend.app.security.sandbox import global_security_sandbox
        target = query if query else os.getcwd()
        try:
            jailed = global_security_sandbox.validate_path_jail(target)
            return {"status": "success", "tool": tool_name, "jailed_path": jailed, "contained": True}
        except Exception as e:
            return {"status": "violation", "tool": tool_name, "error": str(e), "contained": False}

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
