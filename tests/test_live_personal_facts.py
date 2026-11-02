import httpx
import uuid
import time

time.sleep(3)
client = httpx.Client(base_url="http://localhost:8000", timeout=30)

def run_live_tests():
    print("==================================================")
    print("RUNNING LIVE COMPREHENSIVE PERSONAL FACTS TESTS")
    print("==================================================")

    # 1. Project code same-session recall
    s1 = f"live_sess_code_{uuid.uuid4().hex[:6]}"
    r1_1 = client.post("/api/conversations", json={"message": "my project code is blue Orbit 555", "session_id": s1}).json()
    print(f"\n[Test 1.1] Prompt: 'my project code is blue Orbit 555'")
    print(f"Routed To: {r1_1.get('routed_to')}")
    print(f"Message:   {r1_1.get('message')}")
    assert r1_1.get("routed_to") == "maya"
    assert "Orbit companion" not in r1_1.get("message", "")
    assert "Orbit (" not in r1_1.get("message", "")

    r1_2 = client.post("/api/conversations", json={"message": "what is my project code", "session_id": s1}).json()
    print(f"[Test 1.2] Prompt: 'what is my project code'")
    print(f"Routed To: {r1_2.get('routed_to')}")
    print(f"Message:   {r1_2.get('message')}")
    assert r1_2.get("routed_to") == "maya"
    assert "BLUE ORBIT 555" in r1_2.get("message", "").upper()
    print(">> TEST 1 (Project Code) -> PASSED!")

    # 2. Favorite color same-session recall
    s2 = f"live_sess_color_{uuid.uuid4().hex[:6]}"
    r2_1 = client.post("/api/conversations", json={"message": "my favorite color is blue", "session_id": s2}).json()
    print(f"\n[Test 2.1] Prompt: 'my favorite color is blue'")
    print(f"Routed To: {r2_1.get('routed_to')}")
    print(f"Message:   {r2_1.get('message')}")
    assert r2_1.get("routed_to") == "maya"

    r2_2 = client.post("/api/conversations", json={"message": "what is my favorite color", "session_id": s2}).json()
    print(f"[Test 2.2] Prompt: 'what is my favorite color'")
    print(f"Routed To: {r2_2.get('routed_to')}")
    print(f"Message:   {r2_2.get('message')}")
    assert r2_2.get("routed_to") == "maya"
    assert "BLUE" in r2_2.get("message", "").upper()
    print(">> TEST 2 (Favorite Color) -> PASSED!")

    # 3. Project name same-session recall
    s3 = f"live_sess_name_{uuid.uuid4().hex[:6]}"
    r3_1 = client.post("/api/conversations", json={"message": "my project name is Apollo 123", "session_id": s3}).json()
    print(f"\n[Test 3.1] Prompt: 'my project name is Apollo 123'")
    print(f"Routed To: {r3_1.get('routed_to')}")
    print(f"Message:   {r3_1.get('message')}")
    assert r3_1.get("routed_to") == "maya"

    r3_2 = client.post("/api/conversations", json={"message": "what is my project name", "session_id": s3}).json()
    print(f"[Test 3.2] Prompt: 'what is my project name'")
    print(f"Routed To: {r3_2.get('routed_to')}")
    print(f"Message:   {r3_2.get('message')}")
    assert r3_2.get("routed_to") == "maya"
    assert "APOLLO 123" in r3_2.get("message", "").upper()
    print(">> TEST 3 (Project Name) -> PASSED!")

    # 4. Arbitrary temporary code same-session recall
    s4 = f"live_sess_temp_{uuid.uuid4().hex[:6]}"
    r4_1 = client.post("/api/conversations", json={"message": "my temporary code is Zebra 918 273", "session_id": s4}).json()
    print(f"\n[Test 4.1] Prompt: 'my temporary code is Zebra 918 273'")
    print(f"Routed To: {r4_1.get('routed_to')}")
    print(f"Message:   {r4_1.get('message')}")
    assert r4_1.get("routed_to") == "maya"

    r4_2 = client.post("/api/conversations", json={"message": "what is my temporary code", "session_id": s4}).json()
    print(f"[Test 4.2] Prompt: 'what is my temporary code'")
    print(f"Routed To: {r4_2.get('routed_to')}")
    print(f"Message:   {r4_2.get('message')}")
    assert r4_2.get("routed_to") == "maya"
    assert "ZEBRA 918 273" in r4_2.get("message", "").upper()
    print(">> TEST 4 (Arbitrary Temporary Code) -> PASSED!")

    # 5. All facts unavailable after New Conversation (reset)
    reset_res = client.post("/api/conversations/reset", json={"session_id": s1}).json()
    s1_fresh = reset_res.get("new_session_id")
    r_reset = client.post("/api/conversations", json={"message": "what is my project code", "session_id": s1_fresh}).json()
    print(f"\n[Test 5] Prompt in Fresh Session B: 'what is my project code'")
    print(f"Routed To: {r_reset.get('routed_to')}")
    print(f"Message:   {r_reset.get('message')}")
    assert r_reset.get("routed_to") == "maya"
    assert "BLUE ORBIT 555" not in r_reset.get("message", "").upper()
    assert "YOUR PROJECT CODE IS 'MAYA'" not in r_reset.get("message", "").upper()
    assert "YOUR PROJECT CODE IS MAYA" not in r_reset.get("message", "").upper()
    print(">> TEST 5 (Session Reset Isolation) -> PASSED!")

    # 6. Explicit handoff to Orbit still routes to Orbit
    s6 = f"live_sess_orbit_{uuid.uuid4().hex[:6]}"
    r6 = client.post("/api/conversations", json={"message": "connect me to Orbit", "session_id": s6}).json()
    print(f"\n[Test 6] Prompt: 'connect me to Orbit'")
    print(f"Speaker:   {r6.get('speaker')}")
    print(f"Routed To: {r6.get('routed_to')}")
    print(f"Message:   {r6.get('message')}")
    assert r6.get("routed_to") == "orbit"
    assert r6.get("speaker") == "Orbit"
    print(">> TEST 6 (Explicit Orbit Handoff) -> PASSED!")

    print("\nALL 6 LIVE SUITE TESTS PASSED WITH 100% SUCCESS!")

if __name__ == "__main__":
    run_live_tests()
