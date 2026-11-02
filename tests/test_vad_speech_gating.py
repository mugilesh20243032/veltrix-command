import pytest
import asyncio
import numpy as np
import soundfile as sf
import tempfile
import os
import json
import websockets
from backend.app.voice.stt_service import global_stt_service
from backend.app.voice.tts_service import global_tts_service

# Needs the CUDA STT stack: run inside the backend container (pytest -m gpu).
pytestmark = pytest.mark.gpu

@pytest.mark.asyncio
async def test_silence_rejection():
    """1. Pure silence fixture -> rejected, no speech detected."""
    sr = 16000
    silence = np.zeros(sr * 2, dtype=np.int16) # 2 seconds of pure silence
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        sf.write(f.name, silence, sr)
        wav_path = f.name

    try:
        with open(wav_path, "rb") as f:
            audio_bytes = f.read()

        res = await global_stt_service.transcribe_audio_file(audio_bytes, filename="silence.wav", session_id="test_silence")
        print("\n--- Silence Test Result ---", res)
        assert res["status"] == "rejected"
        assert res["reason"] == "no_speech_detected"
        assert res["raw_transcript"] == ""
        assert res["confidence_score"] == 0.0
    finally:
        if os.path.exists(wav_path):
            os.remove(wav_path)


@pytest.mark.asyncio
async def test_low_level_background_noise_rejection():
    """2. Low-level ambient noise fixture (fan/mic hiss) -> rejected by VAD."""
    sr = 16000
    np.random.seed(42)
    noise = (np.random.randn(sr * 2) * 60).astype(np.int16) # Low amplitude noise
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        sf.write(f.name, noise, sr)
        wav_path = f.name

    try:
        with open(wav_path, "rb") as f:
            audio_bytes = f.read()

        res = await global_stt_service.transcribe_audio_file(audio_bytes, filename="noise.wav", session_id="test_noise")
        print("\n--- Noise Test Result ---", res)
        assert res["status"] == "rejected"
        assert res["reason"] == "no_speech_detected"
        assert res["raw_transcript"] == ""
    finally:
        if os.path.exists(wav_path):
            os.remove(wav_path)


@pytest.mark.asyncio
async def test_short_transient_click_rejection():
    """3. Short transient click (50ms click impulse) -> rejected by VAD duration filter."""
    sr = 16000
    click_audio = np.zeros(sr * 2, dtype=np.int16)
    click_audio[8000:8800] = (np.random.randn(800) * 15000).astype(np.int16) # 50ms burst
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        sf.write(f.name, click_audio, sr)
        wav_path = f.name

    try:
        with open(wav_path, "rb") as f:
            audio_bytes = f.read()

        res = await global_stt_service.transcribe_audio_file(audio_bytes, filename="click.wav", session_id="test_click")
        print("\n--- Click Test Result ---", res)
        assert res["status"] == "rejected"
        assert res["reason"] == "no_speech_detected"
        assert res["raw_transcript"] == ""
    finally:
        if os.path.exists(wav_path):
            os.remove(wav_path)


@pytest.mark.tts  # synthesizes its audio via Edge-TTS (unofficial endpoint, can 403)
@pytest.mark.asyncio
async def test_short_legitimate_commands():
    """4. Short legitimate commands ('Stop', 'Hey Maya', 'Pause', 'Yes', 'No') -> transcribed successfully."""
    commands = ["Stop", "Hey Maya", "Pause", "Yes", "No"]
    for cmd in commands:
        audio = await global_tts_service.synthesize_speech_audio(cmd, agent_key="maya")
        assert audio is not None and len(audio) > 0

        res = await global_stt_service.transcribe_audio_file(audio, filename=f"{cmd}.mp3", session_id=f"test_{cmd}")
        print(f"\n--- Command '{cmd}' Result ---", res.get("raw_transcript"), res.get("status"))
        assert res["status"] == "success"
        assert len(res["raw_transcript"].strip()) > 0
        assert cmd.lower() in res["raw_transcript"].lower()


@pytest.mark.tts  # synthesizes its audio via Edge-TTS (unofficial endpoint, can 403)
@pytest.mark.asyncio
async def test_normal_sentence_transcription():
    """5. Normal full sentence -> transcribed accurately."""
    sentence = "What's my GPU temperature?"
    audio = await global_tts_service.synthesize_speech_audio(sentence, agent_key="maya")
    res = await global_stt_service.transcribe_audio_file(audio, filename="gpu_temp.mp3", session_id="test_gpu_temp")
    print("\n--- Normal Sentence Result ---", res.get("raw_transcript"))
    assert res["status"] == "success"
    assert "gpu" in res["raw_transcript"].lower() or "temperature" in res["raw_transcript"].lower()


@pytest.mark.tts  # synthesizes its audio via Edge-TTS (unofficial endpoint, can 403)
@pytest.mark.asyncio
async def test_natural_pause_inside_sentence():
    """6. Natural pause inside sentence ('Hey Maya ... [pause] ... what's my GPU temperature?') -> one unified utterance."""
    # Synthesize two parts and join them with 1.0s of silence
    sr = 24000
    part1_bytes = await global_tts_service.synthesize_speech_audio("Hey Maya,", agent_key="maya")
    part2_bytes = await global_tts_service.synthesize_speech_audio("what's my GPU temperature?", agent_key="maya")
    
    # Save both parts to temp files to decode PCM via soundfile
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f1, tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f2:
        f1.write(part1_bytes)
        f2.write(part2_bytes)
        p1, p2 = f1.name, f2.name

    try:
        data1, sr1 = sf.read(p1)
        data2, sr2 = sf.read(p2)
        # Create 1.0s silence bridge
        silence_bridge = np.zeros(int(sr1 * 1.0), dtype=data1.dtype)
        composite = np.concatenate([data1, silence_bridge, data2])

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as fc:
            sf.write(fc.name, composite, sr1)
            composite_path = fc.name

        with open(composite_path, "rb") as f:
            composite_bytes = f.read()

        res = await global_stt_service.transcribe_audio_file(composite_bytes, filename="composite.wav", session_id="test_pause")
        print("\n--- Natural Pause Composite Result ---", res.get("raw_transcript"))
        assert res["status"] == "success"
        raw = res["raw_transcript"].lower()
        # Both parts captured in single transcript
        assert "maya" in raw and ("gpu" in raw or "temperature" in raw)
    finally:
        for p in [p1, p2]:
            if os.path.exists(p):
                os.remove(p)
        if 'composite_path' in locals() and os.path.exists(composite_path):
            os.remove(composite_path)


@pytest.mark.asyncio
async def test_hallucinated_phrase_rejected():
    """8. Hallucination filter: noise/silence artifact is safely rejected without hallucinating 'thank you'."""
    sr = 16000
    noise = (np.random.randn(sr) * 30).astype(np.int16)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        sf.write(f.name, noise, sr)
        p = f.name
    try:
        with open(p, "rb") as f:
            b = f.read()
        res = await global_stt_service.transcribe_audio_file(b, filename="hallucination_noise.wav")
        print("\n--- Hallucination Test Result ---", res)
        assert res["status"] == "rejected"
        assert res["raw_transcript"] == ""
    finally:
        if os.path.exists(p):
            os.remove(p)


@pytest.mark.tts  # synthesizes its audio via Edge-TTS (unofficial endpoint, can 403)
@pytest.mark.asyncio
async def test_multiple_consecutive_voice_commands():
    """9. Multiple consecutive voice commands operate independently."""
    c1 = await global_tts_service.synthesize_speech_audio("Check system health.", agent_key="maya")
    r1 = await global_stt_service.transcribe_audio_file(c1, filename="c1.mp3", session_id="consec_1")
    assert r1["status"] == "success"
    assert "health" in r1["raw_transcript"].lower() or "system" in r1["raw_transcript"].lower()

    await asyncio.sleep(0.5)

    c2 = await global_tts_service.synthesize_speech_audio("List active agents.", agent_key="maya")
    r2 = await global_stt_service.transcribe_audio_file(c2, filename="c2.mp3", session_id="consec_2")
    assert r2["status"] == "success"
    assert "agent" in r2["raw_transcript"].lower() or "active" in r2["raw_transcript"].lower()
