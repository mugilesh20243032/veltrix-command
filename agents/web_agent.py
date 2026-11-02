import logging
from modules.search_module import SearchModule
from llm.model_loader import get_llm

logger = logging.getLogger(__name__)

class WebAgent:
    """
    Responsible for formulating search queries and processing Search API results.
    """
    def __init__(self):
        self.search_module = SearchModule()
        self.llm = get_llm("lightweight")

    def analyze_and_search(self, task_objective: str) -> str:
        """
        Determines the best search query based on the task, executes it, 
        and returns the parsed results.
        """
        logger.info(f"WebAgent analyzing objective: {task_objective}")
        
        # In a real LangChain setup, we would prompt the LLM to generate the optimal query.
        # For simplicity, we just use the objective directly or a simple extraction.
        query = task_objective.replace("Search for", "").strip()
        
        search_results = self.search_module.search(query=query)
        
        return search_results
