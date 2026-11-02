import logging
from typing import Dict, Any, List
# We'll use the vector store from our modules
from memory.vector_store import VectorStoreManager
from llm.model_loader import get_llm

logger = logging.getLogger(__name__)

class MemoryAgent:
    """
    Agent responsible for analyzing whether something needs to be remembered,
    retrieving memories, and summarizing past context for other agents.
    """
    def __init__(self):
        self.vector_store = VectorStoreManager()
        # Uses lightweight model for quick memory sorting
        self.llm = get_llm("lightweight", temperature=0.3)

    def extract_context(self, session_id: str, current_query: str) -> str:
        """
        Retrieves relevant history based on the current query to pass to the planner.
        Note: In reality we would embed the current_query to match vector_store.
        Here we mock the query vector for simplicity.
        """
        logger.info(f"Retrieving memory context for session {session_id}")
        query_vector = [0.1] * 1536  # Mock embedding vector
        
        memories = self.vector_store.retrieve_memory(session_id, query_vector)
        
        if not memories:
            return "No relevant past context found."
            
        context_str = "\n".join([m.get('text', '') for m in memories])
        return context_str

    def store_interaction(self, session_id: str, interaction_summary: str):
        """
        Stores the outcome of an action or conversation into long-term memory.
        """
        logger.info("Storing interaction in memory.")
        # We would embed the summary here
        mock_vector = [0.1] * 1536
        self.vector_store.store_memory(
            session_id=session_id,
            text=interaction_summary,
            vector=mock_vector,
            metadata={"type": "interaction"}
        )
        return True
