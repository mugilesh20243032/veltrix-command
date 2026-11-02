import asyncio
import os
import sys

sys.path.insert(0, os.path.abspath("."))

from backend.app.agents.graph import langgraph_agentic_workflow
from backend.app.agents.registry import global_agent_registry
from backend.app.services.llm_provider import global_llm_provider

async def main():
    global_agent_registry.load_definitions()

    print("\n" + "="*60)
    print("SCENARIO 1: LIVE OR RESEARCH-ENGINE QUERY")
    print("Utterance: 'What are the latest NVIDIA GPU releases?'")
    print("="*60)
    state1 = await langgraph_agentic_workflow.ainvoke({
        "user_input": "What are the latest NVIDIA GPU releases?",
        "current_agent": "maya"
    })
    print(f"Intent: {state1.get('intent')}")
    print(f"Target Agent: {state1.get('target_agent')}")
    print(f"Current Agent: {state1.get('current_agent')}")
    print(f"Response: {state1.get('agent_response')}")

    print("\n" + "="*60)
    print("SCENARIO 2: DIRECT FALLBACK COMPLETION WHEN RESEARCH UNAVAILABLE")
    print("="*60)
    res_unavailable = global_llm_provider._fallback_completion(
        prompt="What are the latest NVIDIA GPU releases?",
        system_prompt="You are Aria, AI Research Specialist."
    )
    print(f"Fallback response: '{res_unavailable}'")

    print("\n" + "="*60)
    print("VERIFICATION OF OTHER CORE INTENTS IN P1.6")
    print("="*60)
    res_gpu_def = global_llm_provider._fallback_completion(
        prompt="What does GPU mean?",
        system_prompt="You are Maya."
    )
    print(f"Conceptual GPU definition: '{res_gpu_def}'")

    res_vram = await langgraph_agentic_workflow.ainvoke({
        "user_input": "How much VRAM I am using currently?",
        "current_agent": "maya"
    })
    print(f"VRAM Telemetry response: '{res_vram.get('agent_response')}'")

if __name__ == "__main__":
    asyncio.run(main())
