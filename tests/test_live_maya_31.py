import httpx
import uuid

client = httpx.Client(base_url="http://localhost:8000", timeout=30)

def run_live_test_31():
    print("==================================================")
    print("RUNNING LIVE API VERIFICATION FOR MAYA TEST 31")
    print("==================================================")

    # 1. TEST A: Personal fact within session
    sess_a = f"sess_31_a_{uuid.uuid4().hex[:6]}"
    p1 = "my project code is blue Orbit 555"
    r1 = client.post("/api/conversations", json={"message": p1, "session_id": sess_a}).json()
    print(f"\n[Turn 1] Prompt: '{p1}'")
    print(f"Speaker:   {r1.get('speaker')}")
    print(f"Routed To: {r1.get('routed_to')}")
    print(f"Message:   {r1.get('message')}")
    assert r1.get("routed_to") == "maya"
    assert "Orbit companion" not in r1.get("message", "")
    assert "Orbit (" not in r1.get("message", "")

    p2 = "what is my project code"
    r2 = client.post("/api/conversations", json={"message": p2, "session_id": sess_a}).json()
    print(f"\n[Turn 2] Prompt: '{p2}'")
    print(f"Speaker:   {r2.get('speaker')}")
    print(f"Routed To: {r2.get('routed_to')}")
    print(f"Message:   {r2.get('message')}")
    assert r2.get("routed_to") == "maya"
    assert "BLUE ORBIT 555" in r2.get("message", "").upper()
    print("TEST A -> PASSED!")

    # 2. TEST B: New Conversation Reset
    reset_res = client.post("/api/conversations/reset", json={"session_id": sess_a}).json()
    sess_b = reset_res.get("new_session_id")
    print(f"\n[Reset] Reset sess_a -> fresh sess_b: {sess_b}")

    p3 = "what is my project code"
    r3 = client.post("/api/conversations", json={"message": p3, "session_id": sess_b}).json()
    print(f"\n[Turn 3 in Fresh Session B] Prompt: '{p3}'")
    print(f"Speaker:   {r3.get('speaker')}")
    print(f"Routed To: {r3.get('routed_to')}")
    print(f"Message:   {r3.get('message')}")
    assert r3.get("routed_to") == "maya"
    assert "BLUE ORBIT 555" not in r3.get("message", "").upper()
    assert "YOUR PROJECT CODE IS 'MAYA'" not in r3.get("message", "").upper()
    assert "YOUR PROJECT CODE IS MAYA" not in r3.get("message", "").upper()
    print("TEST B -> PASSED!")

    # 3. TEST C: Agent discovery still works
    sess_c = f"sess_31_c_{uuid.uuid4().hex[:6]}"
    p4 = "who should I talk to for LLM optimization?"
    r4 = client.post("/api/conversations", json={"message": p4, "session_id": sess_c}).json()
    print(f"\n[Turn 4] Prompt: '{p4}'")
    print(f"Speaker:   {r4.get('speaker')}")
    print(f"Routed To: {r4.get('routed_to')}")
    print(f"Recs:      {r4.get('recommended_agents')}")
    print(f"Message:   {r4.get('message')}")
    rec_keys = [a.get("agent_key") if isinstance(a, dict) else a for a in r4.get("recommended_agents", [])]
    assert "byte" in rec_keys or r4.get("routed_to") == "byte" or "Byte" in r4.get("message", "")
    print("TEST C -> PASSED!")

    # 4. TEST D: Explicit handoff to Orbit still works
    sess_d = f"sess_31_d_{uuid.uuid4().hex[:6]}"
    p5 = "connect me to Orbit"
    r5 = client.post("/api/conversations", json={"message": p5, "session_id": sess_d}).json()
    print(f"\n[Turn 5] Prompt: '{p5}'")
    print(f"Speaker:   {r5.get('speaker')}")
    print(f"Routed To: {r5.get('routed_to')}")
    print(f"Message:   {r5.get('message')}")
    assert r5.get("routed_to") == "orbit"
    assert r5.get("speaker") == "Orbit"
    print("TEST D -> PASSED!")

    print("\nALL LIVE API TESTS PASSED WITH 100% ACCURACY!")

if __name__ == "__main__":
    run_live_test_31()
