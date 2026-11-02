"""Kokoro engine: graceful failure (unit) and real CUDA synthesis for every agent (gpu)."""
import hashlib
import io
import wave

import pytest

from backend.app.voice.kokoro_engine import KokoroEngine, KokoroUnavailable
from backend.app.voice.voice_roster import AGENT_VOICES


def test_warmup_never_raises_when_kokoro_is_unavailable():
    engine = KokoroEngine(device="cpu")

    def fail(device):
        raise KokoroUnavailable("no model")

    engine._load = fail
    assert engine.warmup() is False


def test_synthesize_raises_a_typed_error_when_unavailable():
    engine = KokoroEngine(device="cpu")
    engine._load = lambda device: (_ for _ in ()).throw(KokoroUnavailable("no model"))
    with pytest.raises(KokoroUnavailable):
        engine.synthesize("hello", "af_heart")


@pytest.mark.gpu
def test_every_agent_gets_real_distinct_audio_on_cuda():
    """Run inside the backend container: `pytest -m gpu tests/test_kokoro_engine.py`."""
    import torch
    from backend.app.voice.kokoro_engine import global_kokoro_engine as engine

    assert torch.cuda.is_available(), "this test needs the CUDA container"
    line = "Hello, this is a short voice check."
    digests = {}
    for agent, voice in AGENT_VOICES.items():
        wav = engine.synthesize(line, voice.voice, voice.speed)
        with wave.open(io.BytesIO(wav)) as w:
            assert w.getframerate() == 24000 and w.getnchannels() == 1
            assert w.getnframes() / w.getframerate() > 0.8, f"{agent}: audio too short"
        digests[agent] = hashlib.md5(wav).hexdigest()

    assert engine.device == "cuda"
    assert len(set(digests.values())) == len(AGENT_VOICES), "two agents produced identical audio"
