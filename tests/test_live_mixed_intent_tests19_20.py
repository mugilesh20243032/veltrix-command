import httpx
import uuid
import sys

client = httpx.Client(base_url="http://localhost:8000", timeout=30)

def test_live_mixed_intent():
    print("==================================================")
    print("RUNNING LIVE API VERIFICATION FOR TESTS 19 & 20")
    print("==================================================")

    # TEST 19
    sess_19 = f"sess_test_19_{uuid.uuid4().hex[:6]}"
    p19 = "actually I think Tara would be better connect me to Tara"
    r19 = client.post("/api/conversations", json={"message": p19, "session_id": sess_19}).json()
    print(f"\n[TEST 19] Prompt: '{p19}'")
    print(f"Response Speaker: {r19.get('speaker')}")
    print(f"Routed To:        {r19.get('routed_to')}")
    print(f"Message:          {r19.get('message')}")
    assert r19.get("routed_to") == "tara"
    assert r19.get("speaker") == "Tara"
    print("TEST 19 -> PASSED!")

    # TEST 20
    sess_20 = f"sess_test_20_{uuid.uuid4().hex[:6]}"
    p20 = "why did you recommend architect instead of Tara but now connect me to Tara"
    r20 = client.post("/api/conversations", json={"message": p20, "session_id": sess_20}).json()
    print(f"\n[TEST 20] Prompt: '{p20}'")
    print(f"Response Speaker: {r20.get('speaker')}")
    print(f"Routed To:        {r20.get('routed_to')}")
    print(f"Message:          {r20.get('message')}")
    assert r20.get("routed_to") == "tara"
    assert r20.get("speaker") == "Tara"
    print("TEST 20 -> PASSED!")

    # VARIATION 1
    sess_v1 = f"sess_test_v1_{uuid.uuid4().hex[:6]}"
    pv1 = "Why did you recommend Architect instead of Tara? Connect me to Tara."
    rv1 = client.post("/api/conversations", json={"message": pv1, "session_id": sess_v1}).json()
    print(f"\n[VARIATION 1] Prompt: '{pv1}'")
    print(f"Response Speaker: {rv1.get('speaker')} | Routed To: {rv1.get('routed_to')}")
    assert rv1.get("routed_to") == "tara"
    assert rv1.get("speaker") == "Tara"
    print("VARIATION 1 -> PASSED!")

    # VARIATION 2
    sess_v2 = f"sess_test_v2_{uuid.uuid4().hex[:6]}"
    pv2 = "Why did you choose Architect? I want to talk to Tara."
    rv2 = client.post("/api/conversations", json={"message": pv2, "session_id": sess_v2}).json()
    print(f"\n[VARIATION 2] Prompt: '{pv2}'")
    print(f"Response Speaker: {rv2.get('speaker')} | Routed To: {rv2.get('routed_to')}")
    assert rv2.get("routed_to") == "tara"
    assert rv2.get("speaker") == "Tara"
    print("VARIATION 2 -> PASSED!")

    # VARIATION 3
    sess_v3 = f"sess_test_v3_{uuid.uuid4().hex[:6]}"
    pv3 = "Actually switch me to Shield."
    rv3 = client.post("/api/conversations", json={"message": pv3, "session_id": sess_v3}).json()
    print(f"\n[VARIATION 3] Prompt: '{pv3}'")
    print(f"Response Speaker: {rv3.get('speaker')} | Routed To: {rv3.get('routed_to')}")
    assert rv3.get("routed_to") == "shield"
    assert rv3.get("speaker") == "Shield"
    print("VARIATION 3 -> PASSED!")

    # PURE CHALLENGE TEST 1
    sess_pc1 = f"sess_test_pc1_{uuid.uuid4().hex[:6]}"
    ppc1 = "Why did you recommend Tara instead of Architect?"
    rpc1 = client.post("/api/conversations", json={"message": ppc1, "session_id": sess_pc1}).json()
    print(f"\n[PURE CHALLENGE 1] Prompt: '{ppc1}'")
    print(f"Response Speaker: {rpc1.get('speaker')} | Routed To: {rpc1.get('routed_to')}")
    assert rpc1.get("routed_to") == "maya"
    assert rpc1.get("speaker") == "Maya"
    print("PURE CHALLENGE 1 -> PASSED!")

    # PURE CHALLENGE TEST 2
    sess_pc2 = f"sess_test_pc2_{uuid.uuid4().hex[:6]}"
    ppc2 = "Why did you choose Architect?"
    rpc2 = client.post("/api/conversations", json={"message": ppc2, "session_id": sess_pc2}).json()
    print(f"\n[PURE CHALLENGE 2] Prompt: '{ppc2}'")
    print(f"Response Speaker: {rpc2.get('speaker')} | Routed To: {rpc2.get('routed_to')}")
    assert rpc2.get("routed_to") == "maya"
    assert rpc2.get("speaker") == "Maya"
    print("PURE CHALLENGE 2 -> PASSED!")

    print("\nALL LIVE API TESTS PASSED WITH 100% SUCCESS!")

if __name__ == "__main__":
    test_live_mixed_intent()
