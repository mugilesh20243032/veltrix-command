import httpx
import json
import time

time.sleep(3) # Wait for container warmup
client = httpx.Client(base_url="http://localhost:8000", timeout=30)
session_id = "test_continuous_maya_session_v1"

conversation_turns = [
    "What is 2 + 2?",
    "What is the capital of France?",
    "What is the largest planet in our solar system?",
    "I want to optimize my AI system.",
    "I mean LLM inference optimization."
]

print("=== STARTING CONTINUOUS CONVERSATION VERIFICATION ===")
for turn, msg in enumerate(conversation_turns, 1):
    r = client.post("/api/conversations", json={"message": msg, "session_id": session_id})
    data = r.json()
    speaker = data.get("speaker")
    recs = [a.get("name") for a in data.get("recommended_agents", [])]
    resp = data.get("message", "")
    print(f"\n[TURN {turn}] User: '{msg}'")
    print(f"Speaker: {speaker} | Recommendations: {recs}")
    print(f"Maya/Agent Response:\n{resp}")
print("\n=== CONVERSATION VERIFICATION COMPLETE ===")
