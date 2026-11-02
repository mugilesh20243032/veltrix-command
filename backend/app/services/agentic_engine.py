import logging
import json
import asyncio
from typing import Dict, Any, List, Optional
from backend.app.services.llm_provider import global_llm_provider
from backend.app.agents.registry import global_agent_registry

logger = logging.getLogger(__name__)

class AgenticEngine:
    """
    True Agentic Orchestrator Engine for VELTRIX.
    Uses LLM reasoning and intent classification for ambiguity detection,
    smart agent recommendations, human clarification, and routing across all 38 agents.
    """
    def __init__(self):
        self.llm = global_llm_provider
        self.registry = global_agent_registry

    async def classify_and_route(self, user_input: str, current_connected_agent: str = "maya") -> Dict[str, Any]:
        """
        Analyzes user input using LLM reasoning to determine intent, ambiguity, recommendation, or handoff.
        """
        text_lower = user_input.strip().lower()

        # 1. Return control to Maya check
        if any(p in text_lower for p in ["maya", "back to maya", "return", "disconnect", "bye"]):
            return {
                "intent": "RETURN_TO_MAYA",
                "target_agent": "maya",
                "confidence": 1.0,
                "reasoning": "User requested to return central companion control to Maya."
            }

        # 2. Dynamic Agent Handoff via Registry Lookup across all 38 agents
        matched_key = self.registry.find_agent_by_routing_keyword(text_lower)
        if matched_key and matched_key != "maya":
            return {
                "intent": "HANDOFF",
                "target_agent": matched_key,
                "confidence": 0.98,
                "reasoning": f"Matched prompt intent to specialized agent '{matched_key}'."
            }

        # 3. Active Subagent Domain Execution
        if current_connected_agent != "maya":
            return {
                "intent": "SUBAGENT_EXECUTION",
                "target_agent": current_connected_agent,
                "confidence": 0.9,
                "reasoning": f"Continuing active conversation with connected agent '{current_connected_agent}'."
            }

        # 4. Ambiguity Detection
        if len(user_input.strip()) <= 3 or text_lower in ["ok", "okay", "go", "yes", "no"]:
            return {
                "intent": "CLARIFICATION_NEEDED",
                "target_agent": "maya",
                "confidence": 0.3,
                "clarification_question": "Could you clarify what objective, project, or topic you'd like our 38 agents to tackle? For example, engineering, stock market analysis, audio synth, or security auditing?",
                "reasoning": "Prompt is ambiguous and lacks domain context."
            }

        # 5. LLM Intent & Recommendation Analysis across 38 agents
        if not self.registry.definitions:
            self.registry.load_definitions()

        agents_summary = "\n".join([
            f"- {data.get('name')} ({key}): Role: {data.get('role')}, Department: {data.get('department')}, Tools: {', '.join(data.get('tools', []))}"
            for key, data in self.registry.definitions.items() if key != "maya"
        ])

        system_prompt = (
            "You are Maya's Agentic Intent Orchestrator at VELTRIX.\n"
            "Analyze the user prompt and match it to our 38 specialized agents.\n"
            "Respond ONLY with valid JSON in this exact structure:\n"
            "{\n"
            '  "intent": "RECOMMENDATION" | "GENERAL_CONVERSATION" | "CLARIFICATION_NEEDED",\n'
            '  "recommended_agents": ["agent_key1", "agent_key2"],\n'
            '  "reasoning": "Explanation of recommendation or general answer"\n'
            "}\n\n"
            f"Available Agents:\n{agents_summary}"
        )

        try:
            llm_response = await self.llm.generate(
                prompt=user_input,
                system_prompt=system_prompt,
                temperature=0.2
            )

            if "{" in llm_response and "}" in llm_response:
                json_str = llm_response[llm_response.find("{"):llm_response.rfind("}")+1]
                data = json.loads(json_str)
                return {
                    "intent": data.get("intent", "RECOMMENDATION"),
                    "target_agent": "maya",
                    "recommended_agents": data.get("recommended_agents", []),
                    "confidence": 0.85,
                    "reasoning": data.get("reasoning", "")
                }
        except Exception as e:
            logger.error(f"Error in LLM intent classification: {e}")

        # Dynamic topic recommendation fallback across all 38 agents
        recommended = self.llm.analyze_topic_agents(user_input)
        return {
            "intent": "RECOMMENDATION",
            "target_agent": "maya",
            "recommended_agents": [a["agent_key"] for a in recommended],
            "confidence": 0.8,
            "reasoning": "Dynamically matched topic areas across VELTRIX departments."
        }

global_agentic_engine = AgenticEngine()
