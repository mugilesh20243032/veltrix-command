"""TTS_ENGINE decides whether the server produces audio, and with which engine."""
import pytest

from backend.app.config import settings
from backend.app.voice import kokoro_engine
from backend.app.voice.tts_service import TTSService


@pytest.mark.asyncio
@pytest.mark.parametrize("engine", ["browser", "webspeech", "BROWSER"])
async def test_browser_engines_return_no_server_audio(monkeypatch, engine):
    monkeypatch.setattr(settings, "TTS_ENGINE", engine)
    assert await TTSService().synthesize_speech_audio("Hello there", agent_key="maya") is None


@pytest.mark.asyncio
async def test_empty_text_returns_none_for_any_engine(monkeypatch):
    monkeypatch.setattr(settings, "TTS_ENGINE", "kokoro")
    assert await TTSService().synthesize_speech_audio("   ") is None


@pytest.mark.asyncio
async def test_kokoro_uses_the_agents_own_voice_and_emotion_speed(monkeypatch):
    monkeypatch.setattr(settings, "TTS_ENGINE", "kokoro")
    seen = {}

    def fake_synthesize(text, voice, speed):
        seen.update(text=text, voice=voice, speed=speed)
        return b"RIFFfake-wav"

    monkeypatch.setattr(kokoro_engine.global_kokoro_engine, "synthesize", fake_synthesize)

    audio = await TTSService().synthesize_speech_audio("[emotion: cheerful] Good morning", agent_key="warren", emotion="cheerful")

    assert audio == b"RIFFfake-wav"
    assert seen["voice"] == "bm_george"            # Warren's roster voice
    assert seen["text"] == "Good morning"          # emotion tag stripped before speaking
    assert seen["speed"] == pytest.approx(0.95 * 1.06)  # agent pace x cheerful (+6%)


@pytest.mark.asyncio
async def test_different_agents_get_different_voices(monkeypatch):
    monkeypatch.setattr(settings, "TTS_ENGINE", "kokoro")
    voices = {}

    def fake_synthesize(text, voice, speed):
        voices[text] = voice
        return b"RIFFx"

    monkeypatch.setattr(kokoro_engine.global_kokoro_engine, "synthesize", fake_synthesize)
    svc = TTSService()
    for agent in ("maya", "byte", "warren"):
        await svc.synthesize_speech_audio(agent, agent_key=agent)

    assert len(set(voices.values())) == 3


@pytest.mark.asyncio
async def test_kokoro_failure_falls_back_to_edge_instead_of_silence(monkeypatch):
    monkeypatch.setattr(settings, "TTS_ENGINE", "kokoro")

    def boom(text, voice, speed):
        raise kokoro_engine.KokoroUnavailable("no model")

    monkeypatch.setattr(kokoro_engine.global_kokoro_engine, "synthesize", boom)
    edge_calls = []

    class FakeCommunicate:
        def __init__(self, *a, **k):
            edge_calls.append(1)

        async def stream(self):
            yield {"type": "audio", "data": b"mp3"}

    import edge_tts
    monkeypatch.setattr(edge_tts, "Communicate", FakeCommunicate)

    assert await TTSService().synthesize_speech_audio("hello", agent_key="maya") == b"mp3"
    assert edge_calls == [1]


@pytest.mark.asyncio
async def test_piper_is_unimplemented_warns_once_and_uses_edge(monkeypatch, caplog):
    monkeypatch.setattr(settings, "TTS_ENGINE", "piper")
    svc = TTSService()

    class FakeCommunicate:
        def __init__(self, *a, **k):
            pass

        async def stream(self):
            yield {"type": "audio", "data": b"mp3"}

    import edge_tts
    monkeypatch.setattr(edge_tts, "Communicate", FakeCommunicate)
    with caplog.at_level("WARNING"):
        await svc.synthesize_speech_audio("one")
        await svc.synthesize_speech_audio("two")

    assert sum("not implemented" in r.message for r in caplog.records) == 1
