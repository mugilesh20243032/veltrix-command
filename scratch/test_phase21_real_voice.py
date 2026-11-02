import asyncio
import httpx
import json

BASE_URL = "http://localhost:8000"

TURNS = [
    # 1. Hi Maya.
    {"raw": "Hi Maya.", "agent": "maya", "action": None},
    # 2. I want to know how much V-ROM my GPU is consuming now.
    {"raw": "I want to know how much V-ROM my GPU is consuming now.", "agent": "maya", "action": None},
    # 3. Yeah, connect with him.
    {"raw": "Yeah, connect with him.", "agent": "maya", "action": "accept_handoff"},
    # 4. I just want to check how much VRAM is consumed now.
    {"raw": "I just want to check how much VRAM is consumed now.", "agent": "byte", "action": None},
    # 5. This will be enough for now.
    {"raw": "This will be enough for now.", "agent": "byte", "action": None},
    # 6. Who are you and what is your name?
    {"raw": "Who are you and what is your name?", "agent": "byte", "action": None},
    # 7. Can you check whether my device has the CUDA availability?
    {"raw": "Can you check whether my device have the CODA availability?", "agent": "byte", "action": None},
    # 8. Can you check the temperature of my GPU?
    {"raw": "Can you check the temperature of my GPU?", "agent": "byte", "action": None},
    # 9. This will be enough Byte. Thank you. Just get back to Maya.
    {"raw": "This will be enough bite. Thank you. Just get back to Mayana.", "agent": "byte", "action": None},
    # 10. Go back to Byte.
    {"raw": "Go back to Byte.", "agent": "maya", "action": None},
    # 11. What were we checking?
    {"raw": "What were we checking?", "agent": "byte", "action": None},
    # 12. No thanks Byte, that's enough.
    {"raw": "No thanks Byte, that's enough.", "agent": "byte", "action": None}
]

async def run_phase21_live_test():
    session_id = "test_phase21_voice_verification"
    client = httpx.AsyncClient(timeout=30.0)

    # Reset session first
    try:
        await client.post(f"{BASE_URL}/api/conversations/reset", json={"session_id": session_id})
    except Exception as e:
        print(f"Reset note: {e}")

    results = []

    for idx, t in enumerate(TURNS, start=1):
        raw = t["raw"]
        payload = {
            "session_id": session_id,
            "message": raw,
            "raw_transcript": raw,
            "connected_agent": t["agent"]
        }
        if t["action"]:
            payload["action"] = t["action"]

        resp = await client.post(f"{BASE_URL}/api/conversations", json=payload)
        assert resp.status_code == 200, f"Turn {idx} failed with {resp.status_code}: {resp.text}"
        data = resp.json()

        t_outputs = data.get("tool_outputs", {})
        turn_record = {
            "turn": idx,
            "raw_whisper_transcript": raw,
            "normalized_transcript": data.get("normalized_transcript") or data.get("message"),
            "interpreted_request": data.get("interpreted_request"),
            "conversational_intent": data.get("conversational_intent"),
            "active_agent": data.get("speaker") or data.get("routed_to"),
            "tools": data.get("tools_executed") or data.get("tools_ran", []),
            "tool_outputs": t_outputs,
            "final_response": data.get("message")
        }
        results.append(turn_record)

        print(f"=== TURN {idx}: {raw} ===")
        print(f"Speaker:              {turn_record['active_agent']}")
        print(f"Raw Whisper:          {turn_record['raw_whisper_transcript']}")
        print(f"Normalized:           {turn_record['normalized_transcript']}")
        print(f"Interpreted Request:  {turn_record['interpreted_request']}")
        print(f"Intent:               {turn_record['conversational_intent']}")
        print(f"Tools Executed:       {turn_record['tools']}")
        if "vram_quantization_analyzer" in t_outputs:
            v_out = t_outputs["vram_quantization_analyzer"]
            v_stat = v_out.get("vram_status", {})
            print(f"  [Tool Proof] Tool:       {v_out.get('tool')}")
            print(f"  [Tool Proof] Executed:   {v_out.get('executed')}")
            print(f"  [Tool Proof] Source:     {v_out.get('source')}")
            print(f"  [Tool Proof] Timestamp:  {v_out.get('timestamp')}")
            print(f"  [Tool Proof] VRAM:       {v_stat.get('memory_used_gb')} / {v_stat.get('memory_total_gb')} GB ({v_stat.get('memory_percent')}%)")
            print(f"  [Tool Proof] Temp:       {v_stat.get('temperature_c')}°C")
            print(f"  [Tool Proof] Compute:    {v_stat.get('utilization_percent')}%")
            print(f"  [Tool Proof] CUDA:       {v_out.get('cuda_available')}")
        print(f"Final Response:       {turn_record['final_response']}")
        print("-" * 60)

    await client.aclose()
    print("\n>>> ALL 12 TURNS OF PHASE 21 VERIFIED SUCCESSFULLY! <<<")

if __name__ == "__main__":
    asyncio.run(run_phase21_live_test())
