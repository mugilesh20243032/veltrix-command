import httpx
import json
import time

time.sleep(3) # Wait for backend warmup
client = httpx.Client(base_url="http://localhost:8000", timeout=30)

print("=== TEST SEQUENCE A: Byte -> 'get back with Maya' ===")
sess_a = "seq_a_test"
r1 = client.post("/api/conversations", json={"message": "Connect me to Byte.", "session_id": sess_a}).json()
print(f"Turn 1: Speaker={r1.get('speaker')} | Message: {r1.get('message')}")
r2 = client.post("/api/conversations", json={"message": "get back with Maya", "session_id": sess_a}).json()
print(f"Turn 2: Speaker={r2.get('speaker')} | Message: {r2.get('message')}")

print("\n=== TEST SEQUENCE B: Aria -> 'hi Aria how are you' ===")
sess_b = "seq_b_test"
r1 = client.post("/api/conversations", json={"message": "Connect me to Aria.", "session_id": sess_b}).json()
print(f"Turn 1: Speaker={r1.get('speaker')} | Message: {r1.get('message')}")
r2 = client.post("/api/conversations", json={"message": "hi Aria how are you", "session_id": sess_b}).json()
print(f"Turn 2: Speaker={r2.get('speaker')} | Message: {r2.get('message')}")

print("\n=== TEST SEQUENCE C: Fresh Session -> 'hello, connect me to Tara' ===")
sess_c = "seq_c_test"
r1 = client.post("/api/conversations", json={"message": "hello, connect me to Tara", "session_id": sess_c}).json()
print(f"Turn 1: Speaker={r1.get('speaker')} | Message: {r1.get('message')}")

print("\n=== TEST SEQUENCE D: Fresh Session -> 'hi Maya how are you' -> 'hello, connect me to Tara' ===")
sess_d = "seq_d_test"
r1 = client.post("/api/conversations", json={"message": "hi Maya how are you", "session_id": sess_d}).json()
print(f"Turn 1: Speaker={r1.get('speaker')} | Message: {r1.get('message')}")
r2 = client.post("/api/conversations", json={"message": "hello, connect me to Tara", "session_id": sess_d}).json()
print(f"Turn 2: Speaker={r2.get('speaker')} | Message: {r2.get('message')}")
