import httpx
import json

client = httpx.Client(base_url="http://localhost:8000", timeout=30)

queries = [
    ("TEST 1 (Generic)", "I want to optimize my AI system so which specialist should I talk to"),
    ("TEST 2 (Generic)", "My AI system needs optimization."),
    ("TEST 3 (Specific LLM)", "I want to optimize LLM inference speed and VRAM usage."),
    ("TEST 4 (Specific LLM Quant)", "I want to optimize LLM quantization."),
    ("TEST 5 (Specific Multi-Agent)", "My multi-agent pipeline is inefficient and I need better orchestration."),
    ("TEST 6 (Specific Architecture)", "I want to optimize the overall architecture of my AI platform."),
    ("TEST 7 (Specific React UI)", "My React dashboard has poor frontend performance."),
    ("TEST 8 (Specific Backend API)", "My backend API is slow and needs performance optimization.")
]

for label, q in queries:
    r = client.post("/api/conversations", json={"message": q, "session_id": f"sess_{hash(q)}"})
    data = r.json()
    speaker = data.get("speaker")
    recs = [a.get("name") for a in data.get("recommended_agents", [])]
    msg = data.get("message", "")
    print(f"[{label}]\nPrompt: '{q}'\nSpeaker: {speaker} | Recs: {recs}\nMessage: {msg}\n")
