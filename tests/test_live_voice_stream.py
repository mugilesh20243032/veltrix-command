import pytest
import asyncio
import json
import os
import websockets
import httpx
from backend.app.voice.stt_service import global_stt_service
from backend.app.voice.tts_service import global_tts_service

@pytest.mark.asyncio
async def test_direct_stt_and_fix_verification():
    """Verify that transcribe_audio_file operates successfully with real audio and NameError is gone."""
    audio_path = os.path.join(os.path.dirname(__file__), "sample_audio.wav")
    assert os.path.exists(audio_path), f"Audio fixture missing at {audio_path}"
    
    with open(audio_path, "rb") as f:
        audio_bytes = f.read()

    res = await global_stt_service.transcribe_audio_file(
        audio_bytes,
        filename="sample_audio.wav",
        session_id="test_stt_session"
    )

    print("\n--- Direct Faster-Whisper STT Result ---")
    print("Status:", res.get("status"))
    print("Raw Transcript:", res.get("raw_transcript"))
    print("Normalized Transcript:", res.get("normalized_transcript"))
    print("Model:", res.get("model"))
    print("Device:", res.get("device"))
    print("Compute Type:", res.get("compute_type"))
    print("Processing Ms:", res.get("processing_ms"))
    print("Confidence Score:", res.get("confidence_score"))

    assert res["status"] == "success"
    assert "thank you" in res["raw_transcript"].lower()
    # Verify the previous NameError: confidence_level is gone and confidence_score exists
    assert "confidence_score" in res
    assert isinstance(res["confidence_score"], float)
    assert res["model"] is not None
    assert res["device"] is not None
    assert res["compute_type"] is not None


@pytest.mark.asyncio
async def test_websocket_voice_stream_binary():
    """Verify real binary audio streaming to /api/voice/stream WebSocket and Faster-Whisper finalization."""
    audio_path = os.path.join(os.path.dirname(__file__), "sample_audio.wav")
    with open(audio_path, "rb") as f:
        audio_bytes = f.read()

    uri = "ws://127.0.0.1:8000/api/voice/stream"
    async with websockets.connect(uri) as ws:
        # Stream chunks simulating MediaRecorder binary intervals
        chunk_size = 1024
        for i in range(0, len(audio_bytes), chunk_size):
            chunk = audio_bytes[i:i + chunk_size]
            await ws.send(chunk)
            await asyncio.sleep(0.01)

        # Send finalize command
        await ws.send(json.dumps({
            "action": "finalize",
            "session_id": "ws_test_e2e"
        }))

        # Await final_transcript response
        raw_resp = await asyncio.wait_for(ws.recv(), timeout=15.0)
        resp = json.loads(raw_resp)

        print("\n--- WebSocket /api/voice/stream Final Transcript ---")
        print("Type:", resp.get("type"))
        print("Raw:", resp.get("raw_transcript"))
        print("Normalized:", resp.get("normalized_transcript"))
        print("Model:", resp.get("model"))
        print("Device:", resp.get("device"))
        print("Compute Type:", resp.get("compute_type"))
        print("Processing Ms:", resp.get("processing_ms"))
        print("Confidence:", resp.get("confidence_score"))

        assert resp["type"] == "final_transcript"
        assert "thank you" in resp["raw_transcript"].lower()
        assert resp["model"] != ""
        assert resp["device"] != ""
        assert resp["compute_type"] != ""
        assert resp["processing_ms"] > 0
        assert resp["confidence_score"] > 0


@pytest.mark.asyncio
async def test_end_to_end_maya_phrases():
    """
    Generate authentic Edge-TTS audio for the 2 user-specified test phrases:
    1. 'Hi Maya, are you there?'
    2. 'Check the current GPU status.'
    Stream them to Faster-Whisper, and verify end-to-end processing.
    """
    # Phrase 1: "Hi Maya, are you there?"
    tts_audio_1 = await global_tts_service.synthesize_speech_audio("Hi Maya, are you there?", agent_key="maya")
    assert tts_audio_1 is not None and len(tts_audio_1) > 0

    res_1 = await global_stt_service.transcribe_audio_file(
        tts_audio_1,
        filename="phrase1.mp3",
        session_id="phrase1_test"
    )
    print("\n--- Phrase 1 Faster-Whisper Transcript ---")
    print("Raw:", res_1["raw_transcript"])
    print("Normalized:", res_1["normalized_transcript"])
    assert "maya" in res_1["raw_transcript"].lower()

    # Phrase 2: "Check the current GPU status."
    tts_audio_2 = await global_tts_service.synthesize_speech_audio("Check the current GPU status.", agent_key="maya")
    assert tts_audio_2 is not None and len(tts_audio_2) > 0

    res_2 = await global_stt_service.transcribe_audio_file(
        tts_audio_2,
        filename="phrase2.mp3",
        session_id="phrase2_test"
    )
    print("\n--- Phrase 2 Faster-Whisper Transcript ---")
    print("Raw:", res_2["raw_transcript"])
    print("Normalized:", res_2["normalized_transcript"])
    assert "gpu" in res_2["raw_transcript"].lower() or "status" in res_2["raw_transcript"].lower()
