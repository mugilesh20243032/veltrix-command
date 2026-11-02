import httpx
import uuid
import json

client = httpx.Client(base_url="http://localhost:8000", timeout=30)

tests = [
    ("sess_color_" + uuid.uuid4().hex[:6], "my favorite color is blue", "what is my favorite color"),
    ("sess_apollo_" + uuid.uuid4().hex[:6], "my project name is Apollo 123", "what is my project name"),
    ("sess_orbit_" + uuid.uuid4().hex[:6], "my project code is blue Orbit 555", "what is my project code"),
]

for sess, q1, q2 in tests:
    print("====================================")
    print(f"SESSION: {sess}")
    r1 = client.post("/api/conversations", json={"message": q1, "session_id": sess}).json()
    print(f"User 1: {q1}")
    print(f"Maya 1: {r1.get('message')}")
    print(f"Intent 1: {r1.get('intent')} | Routed To 1: {r1.get('routed_to')}")
    
    r2 = client.post("/api/conversations", json={"message": q2, "session_id": sess}).json()
    print(f"User 2: {q2}")
    print(f"Maya 2: {r2.get('message')}")
    print(f"Intent 2: {r2.get('intent')} | Routed To 2: {r2.get('routed_to')}")
