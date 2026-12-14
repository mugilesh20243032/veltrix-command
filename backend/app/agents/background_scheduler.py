import logging
import asyncio
from typing import Dict, Any
from sqlmodel import Session
from backend.app.agents.runtime import AgentRuntime
from backend.app.events.bus import global_event_bus
from backend.app.memory.manager import global_memory_manager

logger = logging.getLogger(__name__)

def grounding(tool_outputs):
    """(grounded, first source url). A routine counts only if at least one tool succeeded with real data; the url is the first link
    any tool returned, found by reading the tool results, so it is a source the tool actually produced."""
    import re
    outputs = tool_outputs if isinstance(tool_outputs, dict) else {}
    ok = [r for r in outputs.values() if isinstance(r, dict) and r.get("status") == "success"]
    if not ok:
        return False, None
    found = re.search(r"https?://[^\s'\"<>\]]+", str(ok))
    return True, found.group(0) if found else None


class BackgroundSchedulerEngine:
    """
    24/7 Autonomous Background Engine:
    Continuously executes background agent tasks (news collection, market analysis,
    geopolitics monitoring, system health checks) without needing manual user prompts.
    """
    def __init__(self, interval_seconds: int = None):
        import os
        if interval_seconds is None:
            self.interval_seconds = int(os.getenv("BACKGROUND_ROUTINE_INTERVAL", "300"))
        else:
            self.interval_seconds = interval_seconds
        self._running = False
        self._task = None

    async def start(self, get_db_session_func):
        from backend.app.config import settings
        if not settings.BACKGROUND_ROUTINES_ENABLED:
            logger.info("[BACKGROUND SCHEDULER] Autonomous routines are off (set BACKGROUND_ROUTINES_ENABLED=true to run them).")
            return
        self._running = True
        self._task = asyncio.create_task(self._run_loop(get_db_session_func))
        logger.info(f"🚀 [BACKGROUND SCHEDULER] 24/7 Autonomous Agent Loop started (interval: {self.interval_seconds}s).")

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            logger.info("🛑 [BACKGROUND SCHEDULER] Autonomous Agent Loop stopped.")

    async def _run_loop(self, get_db_session_func):
        await asyncio.sleep(5)  # Initial delay
        
        routines = [
            ("nova", "Scrape global breaking news headlines and compile today's top 3 world events."),
            ("warren", "Retrieve current market indexes (S&P 500, NASDAQ, Bitcoin) and economic trend summary."),
            ("sentinel", "Analyze top global geopolitical indicators and stability index."),
            ("echo", "Track emerging AI model releases, open-source LLMs, and tech developments."),
            ("atlas", "Conduct automated 24/7 system health inspection and memory storage audit.")
        ]

        routine_index = 0

        while self._running:
            try:
                agent_key, prompt = routines[routine_index % len(routines)]
                routine_index += 1

                logger.info(f"🔄 [AUTONOMOUS BACKGROUND WORK] Executing 24/7 routine for agent '{agent_key.upper()}'")

                runtime = AgentRuntime(agent_key)
                result = await runtime.execute_task_with_tools(prompt)
                grounded, source_url = grounding(result.get("tool_outputs"))
                task_summary_text = str(result.get("result", ""))[:150] if grounded else "No tool returned real data, so nothing was saved."

                if grounded:
                    with get_db_session_func() as session:
                        # Memory and knowledge are written only from what a tool really returned, never from the model's prose alone.
                        global_memory_manager.store_memory(
                            session=session,
                            agent_key=agent_key,
                            session_id="24_7_autonomous_loop",
                            content=f"Autonomous Activity: {task_summary_text}"
                        )
                        if source_url:                 # knowledge needs a source a reader can open
                            from backend.app.knowledge.manager import global_knowledge_manager
                            from backend.app.models.entities import PLATFORM_OWNER
                            global_knowledge_manager.add_knowledge_item(
                                session=session,
                                title=f"Background routine [{agent_key.upper()}]: {prompt[:40]}",
                                claim=task_summary_text,
                                content=str(result.get("result", "")),
                                category="ORGANIZATIONAL",
                                confidence=0.7,
                                source="Background routine (tool-backed)",
                                source_url=source_url,
                                originating_agent=agent_key,
                                user_id=PLATFORM_OWNER,       # the platform's own routine: shared with every account
                            )

                # Emit real-time event so UI displays live activity stream
                await global_event_bus.emit(
                    event_type="agent.background_task.completed",
                    source=agent_key,
                    payload={
                        "agent_key": agent_key,
                        "agent_name": str(runtime.definition.get("name", agent_key.capitalize())),
                        "task_summary": task_summary_text,
                        "status": "COMPLETED" if grounded else "SKIPPED_NO_DATA"
                    }
                )

            except Exception as e:
                logger.error(f"Error in autonomous background loop: {e}")

            await asyncio.sleep(self.interval_seconds)

global_background_scheduler = BackgroundSchedulerEngine()
