import asyncio
import sys
import os

sys.path.insert(0, os.path.abspath("."))

from backend.app.agents.registry import global_agent_registry
from backend.app.agents.graph import langgraph_agentic_workflow

async def manual_test():
    global_agent_registry.load_definitions()
    
    tests = [
        ("A", "Hi Maya, can you check the current GPU status?"),
        ("B", "How much VRAM I am using currently?"),
        ("C", "Get back to Maya."),
        ("D", "What are the latest NVIDIA GPU releases?"),
        ("E", "What does GPU mean?")
    ]
    
    for label, query in tests:
        print(f"\n==================================================")
        print(f"TEST {label}: '{query}'")
        print(f"==================================================")
        
        state = await langgraph_agentic_workflow.ainvoke({
            "user_input": query,
            "current_agent": "byte" if label == "C" else "maya",
            "conversation_history": []
        })
        
        print(f"Intent: {state.get('intent')}")
        print(f"Target Agent: {state.get('target_agent')}")
        print(f"Selected Tools: {state.get('selected_tools')}")
        print(f"Tool Outputs: {state.get('tool_outputs')}")
        print(f"Maya Intro: {state.get('maya_intro')}")
        print(f"Agent Response: {state.get('agent_response')}")

if __name__ == "__main__":
    asyncio.run(manual_test())
