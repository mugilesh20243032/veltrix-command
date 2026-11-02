import logging
from typing import List, Dict, Any

logger = logging.getLogger(__name__)

class ResearchPlanner:
    """
    Decomposes complex research prompts into structured independent sub-tasks
    (e.g., Identify latest release, find official docs, find benchmarks, detect contradictions).
    """

    @staticmethod
    def decompose_query(query: str) -> List[Dict[str, Any]]:
        """Decomposes user query into independent research subtasks."""
        subtasks = [
            {
                "id": "task_1",
                "title": f"Identify latest announcements & primary release details for '{query}'",
                "target_level": "LEVEL_1",
                "query_string": f"{query} official announcement release 2026",
                "status": "PENDING"
            },
            {
                "id": "task_2",
                "title": f"Extract technical documentation & core architecture for '{query}'",
                "target_level": "LEVEL_1",
                "query_string": f"{query} technical documentation specifications",
                "status": "PENDING"
            },
            {
                "id": "task_3",
                "title": f"Retrieve benchmarks, performance metrics & comparisons",
                "target_level": "LEVEL_2",
                "query_string": f"{query} benchmarks performance comparison",
                "status": "PENDING"
            },
            {
                "id": "task_4",
                "title": "Cross-check claims and detect conflicting statements",
                "target_level": "LEVEL_1",
                "query_string": f"{query} limitations critique controversies",
                "status": "PENDING"
            }
        ]
        return subtasks

global_research_planner = ResearchPlanner()
