import httpx
import time
import uuid

time.sleep(3) # Wait for backend container warmup
client = httpx.Client(base_url="http://localhost:8000", timeout=30)

print("=== 1. CRITICAL SESSION ISOLATION TEST (A -> B, C -> D, E -> F) ===")
# Session A -> B
sess_a = f"sess_a_{uuid.uuid4().hex[:6]}"
sess_b = f"sess_b_{uuid.uuid4().hex[:6]}"

r_a = client.post("/api/conversations", json={"message": "connect me to Aria", "session_id": sess_a}).json()
print(f"Session A ('connect me to Aria'): Speaker={r_a.get('speaker')} | RoutedTo={r_a.get('routed_to')}")
assert r_a.get("routed_to") == "aria"

r_b = client.post("/api/conversations", json={"message": "hi Maya how are you", "session_id": sess_b}).json()
print(f"Session B ('hi Maya how are you'): Speaker={r_b.get('speaker')} | RoutedTo={r_b.get('routed_to')} | Msg: {r_b.get('message')}")
assert r_b.get("routed_to") == "maya"
assert r_b.get("speaker") == "Maya"

# Session C -> D
sess_c = f"sess_c_{uuid.uuid4().hex[:6]}"
sess_d = f"sess_d_{uuid.uuid4().hex[:6]}"

r_c = client.post("/api/conversations", json={"message": "connect me to Warren", "session_id": sess_c}).json()
print(f"Session C ('connect me to Warren'): Speaker={r_c.get('speaker')} | RoutedTo={r_c.get('routed_to')}")
assert r_c.get("routed_to") == "warren"

r_d = client.post("/api/conversations", json={"message": "hi Maya how are you", "session_id": sess_d}).json()
print(f"Session D ('hi Maya how are you'): Speaker={r_d.get('speaker')} | RoutedTo={r_d.get('routed_to')}")
assert r_d.get("routed_to") == "maya"

# Session E -> F
sess_e = f"sess_e_{uuid.uuid4().hex[:6]}"
sess_f = f"sess_f_{uuid.uuid4().hex[:6]}"

r_e = client.post("/api/conversations", json={"message": "connect me to Byte", "session_id": sess_e}).json()
print(f"Session E ('connect me to Byte'): Speaker={r_e.get('speaker')} | RoutedTo={r_e.get('routed_to')}")
assert r_e.get("routed_to") == "byte"

r_f = client.post("/api/conversations", json={"message": "hi Maya how are you", "session_id": sess_f}).json()
print(f"Session F ('hi Maya how are you'): Speaker={r_f.get('speaker')} | RoutedTo={r_f.get('routed_to')}")
assert r_f.get("routed_to") == "maya"

print("\n=== 2. CROSS-SESSION CONTAMINATION & RESET TEST ===")
sess_1 = f"sess_1_{uuid.uuid4().hex[:6]}"
sess_2 = f"sess_2_{uuid.uuid4().hex[:6]}"
sess_3 = f"sess_3_{uuid.uuid4().hex[:6]}"

client.post("/api/conversations", json={"message": "connect me to Aria", "session_id": sess_1})
client.post("/api/conversations", json={"message": "connect me to Warren", "session_id": sess_2})
client.post("/api/conversations", json={"message": "connect me to Byte", "session_id": sess_3})

q1 = client.post("/api/conversations", json={"message": "how are you doing", "session_id": sess_1}).json()
q2 = client.post("/api/conversations", json={"message": "how are you doing", "session_id": sess_2}).json()
q3 = client.post("/api/conversations", json={"message": "how are you doing", "session_id": sess_3}).json()

print(f"Session 1: {q1.get('speaker')} ({q1.get('routed_to')})")
print(f"Session 2: {q2.get('speaker')} ({q2.get('routed_to')})")
print(f"Session 3: {q3.get('speaker')} ({q3.get('routed_to')})")

assert q1.get("routed_to") == "aria"
assert q2.get("routed_to") == "warren"
assert q3.get("routed_to") == "byte"

# Reset Session 1
reset_res = client.post("/api/conversations/reset", json={"session_id": sess_1}).json()
print(f"Reset Result for Session 1: {reset_res}")
assert reset_res.get("status") == "SUCCESS"

# Verify Session 1 is now Maya, while Session 2 and Session 3 remain unchanged
q1_after = client.post("/api/conversations", json={"message": "hi Maya how are you", "session_id": sess_1}).json()
q2_after = client.post("/api/conversations", json={"message": "how are you doing", "session_id": sess_2}).json()
q3_after = client.post("/api/conversations", json={"message": "how are you doing", "session_id": sess_3}).json()

print(f"Session 1 after reset: {q1_after.get('speaker')} ({q1_after.get('routed_to')})")
print(f"Session 2 after reset of S1: {q2_after.get('speaker')} ({q2_after.get('routed_to')})")
print(f"Session 3 after reset of S1: {q3_after.get('speaker')} ({q3_after.get('routed_to')})")

assert q1_after.get("routed_to") == "maya"
assert q2_after.get("routed_to") == "warren"
assert q3_after.get("routed_to") == "byte"

print("\n=== 3. DIRECT MAYA ADDRESSING WHILE SPECIALIST IS ACTIVE ===")
sess_dm = f"sess_dm_{uuid.uuid4().hex[:6]}"
client.post("/api/conversations", json={"message": "connect me to Aria", "session_id": sess_dm})
dm_res = client.post("/api/conversations", json={"message": "hi Maya how are you", "session_id": sess_dm}).json()
print(f"Active Aria -> 'hi Maya how are you': Speaker={dm_res.get('speaker')} | RoutedTo={dm_res.get('routed_to')} | Message: {dm_res.get('message')}")
assert dm_res.get("routed_to") == "maya"
assert dm_res.get("speaker") == "Maya"

print("\n=== 4. THIRD-PERSON INQUIRY ABOUT MAYA (DO NOT RETURN) ===")
sess_about = f"sess_about_{uuid.uuid4().hex[:6]}"
client.post("/api/conversations", json={"message": "connect me to Warren", "session_id": sess_about})
about_res = client.post("/api/conversations", json={"message": "What is Maya's role in the organization?", "session_id": sess_about}).json()
print(f"Active Warren -> \"What is Maya's role...\": Speaker={about_res.get('speaker')} | RoutedTo={about_res.get('routed_to')} | Message: {about_res.get('message')}")
assert about_res.get("routed_to") == "warren"
assert about_res.get("speaker") == "Warren"

print("\nALL LIVE API TESTS PASSED PERFECTLY!")
