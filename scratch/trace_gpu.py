import sys
import os
import asyncio

# Add project root to sys.path
sys.path.insert(0, os.path.abspath("."))

from backend.app.agents.registry import global_agent_registry
from backend.app.agents.hybrid_router import global_hybrid_router
from backend.app.agents.graph import intent_classifier_node

async def run_trace():
    global_agent_registry.load_definitions()
    
    raw_transcript = "Hi Maya, can you check the current GPU status?"
    
    # Normalization check
    norm_input, matched_agent = global_agent_registry.normalize_agent_names_in_text(raw_transcript)
    print(f"Raw transcript: '{raw_transcript}'")
    print(f"Normalized transcript: '{norm_input}'")
    print(f"Matched agent from normalization: '{matched_agent}'")
    
    # State for intent_classifier_node
    state = {
        "session_id": "test",
        "user_input": raw_transcript,
        "current_agent": "maya",
        "conversation_history": []
    }
    
    res_state = await intent_classifier_node(state)
    print("\n--- intent_classifier_node result ---")
    print(f"Intent: {res_state.get('intent')}")
    print(f"Target Agent: {res_state.get('target_agent')}")
    print(f"Current Agent: {res_state.get('current_agent')}")
    print(f"Recommended Agents: {res_state.get('recommended_agents')}")
    print(f"Agent Response: {res_state.get('agent_response')}")
    
    # Hybrid router route_query direct
    print("\n--- global_hybrid_router.route_query result ---")
    h_res = global_hybrid_router.route_query(raw_transcript)
    print(f"Hybrid Router Intent: {h_res.get('intent')}")
    print(f"Hybrid Router Target: {h_res.get('target_agent')}")
    print(f"Hybrid Router Recommended Agents: {h_res.get('recommended_agents')}")
    print(f"Hybrid Router Agent Response: {h_res.get('agent_response')}")
    
    # Check score calculations
    task_signals = global_hybrid_router._extract_task_signals(norm_input)
    graph_scores = global_hybrid_router._query_neo4j_candidates(task_signals["tokens"])
    rag_scores = global_hybrid_router._query_qdrant_candidates(norm_input)
    final_scores = global_hybrid_router._calculate_candidate_scores(norm_input, task_signals, graph_scores, rag_scores)
    print(f"\nTask Signals Tokens: {task_signals['tokens']}")
    print(f"Task Signals Norm Tokens: {task_signals['norm_tokens']}")
    print(f"Final Candidate Scores: {final_scores}")

if __name__ == "__main__":
    asyncio.run(run_trace())
