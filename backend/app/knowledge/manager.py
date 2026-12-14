import logging
import re
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any, Optional
from sqlmodel import Session, select
from backend.app.models.entities import KnowledgeItem, utc_now, PLATFORM_OWNER

logger = logging.getLogger(__name__)

# Configurable Freshness Policy Durations (in Hours)
FRESHNESS_POLICIES_HOURS = {
    "breaking_news": 1,
    "ai_models": 6,
    "tech_news": 12,
    "science": 24,
    "research_papers": 24 * 7,     # 7 days
    "tech_docs": 24 * 30,          # 30 days
    "tech_stable": 24 * 180,       # 180 days
    "historical": None             # No expiration
}

TEMPORAL_KEYWORDS = [
    "latest", "recent", "today", "yesterday", "this week", "this month",
    "current", "now", "new", "newly released", "recently announced", "2026", "breaking news", "up-to-date",
    "version", "model", "models", "gemini", "gpt", "claude", "release", "released"
]

class KnowledgeManager:
    """
    Continuous Knowledge Intelligence Layer.
    Handles knowledge ingestion, temporal freshness evaluation, cross-agent organizational
    memory sharing, and automated research triggers for stale data.
    """

    @staticmethod
    def is_temporal_query(query: str) -> bool:
        """Determines if a query demands fresh real-time / current information."""
        q_lower = query.lower()
        # Local hardware / system telemetry queries (e.g. 'current GPU status', 'current VRAM usage') refer to local machine state, NOT external web search
        hardware_terms = [
            r'\b(?:gpu|vram|cuda|hardware|system|cpu|memory|utilization|temperature|status|specs|device|telemetry|ram|disk|rtx|nvidia)\b'
        ]
        has_hardware = any(re.search(pat, q_lower) for pat in hardware_terms)
        has_research_signals = any(w in q_lower for w in ["latest", "news", "announced", "market", "released", "release", "article", "paper", "launches", "releases", "upcoming", "buy", "price"])
        
        if has_hardware and not has_research_signals:
            return False

        return any(re.search(r'\b' + re.escape(kw) + r'\b', q_lower) for kw in TEMPORAL_KEYWORDS)

    @staticmethod
    def check_freshness(item: KnowledgeItem) -> bool:
        """Checks if a knowledge item is fresh according to its freshness policy."""
        policy = item.freshness_policy or "tech_news"
        max_hours = FRESHNESS_POLICIES_HOURS.get(policy, 12)

        if max_hours is None:
            return True  # Historical never expires

        age_hours = (utc_now() - item.last_verified_at.replace(tzinfo=timezone.utc)).total_seconds() / 3600.0
        return age_hours <= max_hours

    @staticmethod
    def acting_user(user_id: Optional[str] = None) -> str:
        """Whose knowledge this is: the one named, else the owner of the run in progress, else the local owner."""
        if user_id:
            return user_id
        from backend.app.events import run_events
        ctx = run_events.current_run()
        return ctx.user_id if ctx else "local"

    def query_knowledge(
        self,
        session: Session,
        query: str,
        category: Optional[str] = None,
        limit: int = 5,
        user_id: Optional[str] = None
    ) -> List[KnowledgeItem]:
        """Queries stored knowledge items, ranking by confidence and freshness. A user sees their own items and the platform's
        (PLATFORM_OWNER), never another user's, and never the local owner's: "local" is the single-user owner, and its web
        searches hold that person's private questions (seen: a new account was shown "Can you tell me whether I can run my
        model locally" from the owner's searches before accounts existed)."""
        statement = select(KnowledgeItem).where(KnowledgeItem.user_id.in_({self.acting_user(user_id), PLATFORM_OWNER}))
        if category:
            statement = statement.where(KnowledgeItem.category == category)
        
        # Keyword search matching
        words = [w.lower() for w in query.split() if len(w) > 3]
        if words:
            conditions = [KnowledgeItem.content.ilike(f"%{w}%") for w in words[:3]]
            statement = statement.where(*conditions)

        statement = statement.order_by(KnowledgeItem.last_verified_at.desc()).limit(limit)
        results = session.exec(statement).all()
        return results

    def add_knowledge_item(
        self,
        session: Session,
        title: str,
        claim: str,
        content: str,
        category: str = "CURRENT",
        freshness_policy: str = "tech_news",
        confidence: float = 0.9,
        source: str = "Primary Search",
        source_quality: str = "LEVEL_1",
        source_url: Optional[str] = None,
        originating_agent: str = "aria",
        research_run_id: Optional[str] = None,
        user_id: Optional[str] = None
    ) -> KnowledgeItem:
        """Adds a new verified knowledge item into organizational memory."""
        item = KnowledgeItem(
            title=title,
            claim=claim,
            content=content,
            category=category,
            freshness_policy=freshness_policy,
            confidence=confidence,
            source=source,
            source_quality=source_quality,
            source_url=source_url,
            originating_agent=originating_agent,
            research_run_id=research_run_id,
            user_id=self.acting_user(user_id),
            last_verified_at=utc_now()
        )
        session.add(item)
        session.commit()
        session.refresh(item)
        logger.info(f"[KNOWLEDGE MANAGER] Ingested knowledge item '{title}' from agent '{originating_agent}'")
        return item

global_knowledge_manager = KnowledgeManager()
