import pytest
from datetime import datetime, timezone
from backend.app.knowledge.manager import global_knowledge_manager
from backend.app.research.engine import global_research_engine
from backend.app.models.entities import KnowledgeItem, utc_now

def test_temporal_query_detection():
    assert global_knowledge_manager.is_temporal_query("What is the latest Gemini model in 2026?") == True
    assert global_knowledge_manager.is_temporal_query("Who announced recent breakthroughs today?") == True
    assert global_knowledge_manager.is_temporal_query("How do I write a Python function?") == False

def test_knowledge_freshness_check():
    fresh_item = KnowledgeItem(
        title="Test Item",
        claim="Test Claim",
        content="Test Content",
        freshness_policy="breaking_news",
        last_verified_at=utc_now()
    )
    assert global_knowledge_manager.check_freshness(fresh_item) == True

def test_source_quality_classification():
    assert global_research_engine.classify_source_quality("https://arxiv.org/abs/2401.12345") == "LEVEL_1"
    assert global_research_engine.classify_source_quality("https://techcrunch.com/2026/01/01/ai") == "LEVEL_2"
    assert global_research_engine.classify_source_quality("https://github.com/myrepo/project") == "LEVEL_3"
    assert global_research_engine.classify_source_quality("https://unknown-blog.xyz/post") == "LEVEL_4"
