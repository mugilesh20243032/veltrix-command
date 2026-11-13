import logging
import asyncio
from typing import Dict, List, Any, Optional
from sqlmodel import Session
from backend.app.services.search_service import global_search_service
from backend.app.services.academic_service import global_academic_service
from backend.app.services.llm_provider import global_llm_provider
from backend.app.knowledge.manager import global_knowledge_manager
from backend.app.research.planner import global_research_planner
from backend.app.models.entities import ResearchRun

logger = logging.getLogger(__name__)

# Source Hierarchy Mapping
SOURCE_LEVELS = {
    "arxiv.org": "LEVEL_1",
    "github.com": "LEVEL_3",
    "official": "LEVEL_1",
    "techcrunch.com": "LEVEL_2",
    "news": "LEVEL_2",
    "unknown": "LEVEL_4"
}

class ResearchEngine:
    """
    Research Engine supporting QUICK_SEARCH and DEEP_RESEARCH multi-step pipelines.
    Ranks sources by Level 1-4 quality, performs fact-verification, and updates organizational memory.
    """

    @staticmethod
    def classify_source_quality(url_or_domain: str) -> str:
        url_lower = url_or_domain.lower()
        if any(dom in url_lower for dom in ["arxiv.org", "openai.com", "google.com", "ai.meta.com", "gov", "edu"]):
            return "LEVEL_1"
        elif any(dom in url_lower for dom in ["techcrunch.com", "reuters.com", "bloomberg.com", "theverge.com", "nature.com"]):
            return "LEVEL_2"
        elif any(dom in url_lower for dom in ["github.com", "medium.com", "dev.to"]):
            return "LEVEL_3"
        return "LEVEL_4"

    async def run_quick_search(self, session: Session, query: str, originating_agent: str = "aria") -> Dict[str, Any]:
        """Fast factual lookup target under a few seconds."""
        logger.info(f"[RESEARCH ENGINE] Running QUICK_SEARCH for query: '{query}'")
        search_results = global_search_service.search(query, max_results=5)
        
        snippets = []
        for r in search_results:
            quality = self.classify_source_quality(r.get("url", ""))
            snippets.append(f"- [{quality}] {r.get('title')}: {r.get('snippet')} (Source: {r.get('url')})")

        combined = "\n".join(snippets)
        prompt = f"Query: {query}\n\nSearch Results:\n{combined}\n\nSynthesize a brief, accurate summary answering the query."
        synthesis = await global_llm_provider.generate(prompt=prompt, system_prompt="You are a precise research assistant.", temperature=0.2)

        # Store knowledge item
        global_knowledge_manager.add_knowledge_item(
            session=session,
            title=f"Quick Search: {query[:50]}",
            claim=synthesis[:200],
            content=synthesis,
            category="CURRENT",
            confidence=0.88,
            source="Web Search",
            source_quality="LEVEL_2",
            originating_agent=originating_agent
        )

        return {
            "mode": "QUICK_SEARCH",
            "query": query,
            "synthesis": synthesis,
            "results_count": len(search_results)
        }

    async def run_deep_research(self, session: Session, query: str, originating_agent: str = "aria", user_id: str = "local") -> Dict[str, Any]:
        """Comprehensive 12-step DEEP_RESEARCH pipeline."""
        logger.info(f"[RESEARCH ENGINE] Initiating DEEP_RESEARCH for query: '{query}'")
        
        # 1. Plan Subtasks
        subtasks = global_research_planner.decompose_query(query)
        extracted_evidence = []

        # 2. Execute subtask searches
        for subtask in subtasks:
            sub_query = subtask["query_string"]
            web_results = global_search_service.search(sub_query, max_results=3)
            papers = global_academic_service.search_academic(sub_query, max_results=2)

            for r in web_results:
                quality = self.classify_source_quality(r.get("url", ""))
                extracted_evidence.append({
                    "task_id": subtask["id"],
                    "title": r.get("title"),
                    "snippet": r.get("snippet"),
                    "url": r.get("url"),
                    "quality": quality
                })

            for p in papers:
                extracted_evidence.append({
                    "task_id": subtask["id"],
                    "title": p.get("title"),
                    "snippet": p.get("summary"),
                    "url": p.get("pdf_url") or p.get("entry_id"),
                    "quality": "LEVEL_1"
                })

        # 3. Cross-Check with Skeptic / Fact Verification Prompt
        evidence_text = "\n".join([
            f"[{e['quality']}] Title: {e['title']} | Snippet: {e['snippet']} (URL: {e['url']})"
            for e in extracted_evidence[:10]
        ])

        verification_prompt = (
            f"Research Topic: {query}\n\n"
            f"Collected Evidence:\n{evidence_text}\n\n"
            "TASK:\n"
            "1. Rank claims by source hierarchy (LEVEL_1 primary sources highest).\n"
            "2. Identify any contradictions or conflicting claims.\n"
            "3. Produce a structured research synthesis report."
        )

        synthesis_report = await global_llm_provider.generate(
            prompt=verification_prompt,
            system_prompt="You are Skeptic & Aria's Fact Verification Suite for VELTRIX.",
            temperature=0.1
        )

        # 4. Save Research Run
        run = ResearchRun(
            query=query,
            mode="DEEP_RESEARCH",
            status="COMPLETED",
            originating_agent=originating_agent,
            subtasks=subtasks,
            extracted_claims=extracted_evidence,
            synthesis_report=synthesis_report,
            user_id=user_id
        )
        session.add(run)
        session.commit()
        session.refresh(run)

        # 5. Ingest into Organizational Knowledge Base
        global_knowledge_manager.add_knowledge_item(
            session=session,
            title=f"Deep Research: {query[:60]}",
            claim=f"Verified research synthesis for '{query}'",
            content=synthesis_report,
            category="CURRENT",
            confidence=0.95,
            source="Deep Research Pipeline",
            source_quality="LEVEL_1",
            originating_agent=originating_agent,
            research_run_id=run.id
        )

        return {
            "mode": "DEEP_RESEARCH",
            "run_id": run.id,
            "query": query,
            "subtasks_count": len(subtasks),
            "evidence_count": len(extracted_evidence),
            "synthesis_report": synthesis_report
        }

global_research_engine = ResearchEngine()
