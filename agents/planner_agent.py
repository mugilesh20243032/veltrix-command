import logging
from typing import Dict, Any, List
from llm.model_loader import get_llm
from agents.memory_agent import MemoryAgent

logger = logging.getLogger(__name__)

class PlannerAgent:
    """
    Acts as the main router and brain.
    Implements HITL (Human-In-The-Loop) logic: When there are multiple
    paths or high ambiguity, we return a special status asking for clarification.
    """
    def __init__(self):
        self.llm = get_llm("planner")
        self.memory = MemoryAgent()

    def create_plan(self, session_id: str, user_intent: str) -> Dict[str, Any]:
        """
        Takes the user intent, checks memory context, and decides the next steps.
        """
        logger.info(f"Planner evaluating intent: {user_intent}")
        context = self.memory.extract_context(session_id, user_intent)
        
        # Simple simulated routing logic
        intent_lower = user_intent.lower()
        
        # HITL Hook Check
        # If the user says something ambiguous like "apply to the job", we need to know which one.
        if "apply" in intent_lower and "which" not in intent_lower and "the job" in intent_lower:
             return {
                "status": "needs_clarification",
                "message": "I see you want to apply to a job, but I have several in my recent search history. Should I apply to the remote ones or the local ones?",
                "next_agent": "HITL"
            }
        
        if "job" in intent_lower or "work" in intent_lower:
            return {"status": "success", "next_agent": "JobAgent", "task": user_intent}
            
        elif "resume" in intent_lower or "cv" in intent_lower:
            return {"status": "success", "next_agent": "ResumeAgent", "task": user_intent}
            
        elif "document" in intent_lower or "pdf" in intent_lower or "ppt" in intent_lower or "write" in intent_lower:
            return {"status": "success", "next_agent": "DocumentAgent", "task": user_intent}
            
        elif "search" in intent_lower or "find" in intent_lower or "who" in intent_lower:
            return {"status": "success", "next_agent": "WebAgent", "task": user_intent}
            
        elif "scrape" in intent_lower or "extract" in intent_lower:
            return {"status": "success", "next_agent": "ScraperAgent", "task": user_intent}
            
        elif "terminal" in intent_lower or "run" in intent_lower or "system" in intent_lower:
             return {"status": "success", "next_agent": "SystemAgent", "task": user_intent}
             
        else:
            # General conversation fallback
            return {
                "status": "success", 
                "next_agent": "Conversational", 
                "message": f"Simulated LLM response leveraging context:\n{context}\nAddressing: {user_intent}"
            }
