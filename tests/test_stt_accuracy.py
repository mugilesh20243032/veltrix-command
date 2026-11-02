import pytest
from backend.app.voice.stt_corrector import global_stt_corrector
from backend.app.voice.audio_processor import global_audio_processor
from backend.app.voice.vocabulary import global_voice_vocabulary

def test_phonetic_agent_name_correction():
    res = global_stt_corrector.process_transcript("connect me with arya")
    assert res["final_transcript"] == "connect me with Aria"
    assert res["correction_applied"] is True


@pytest.mark.xfail(
    strict=True,
    reason="Open product decision: 'area' is a plausible Whisper mis-hearing of 'Aria' but is "
           "deliberately not an alias (common English word). Remove xfail if the alias is added.",
)
def test_area_misheard_as_aria_after_handoff_phrase():
    res = global_stt_corrector.process_transcript("connect me with area")
    assert res["final_transcript"] == "connect me with Aria"


def test_speech_self_correction():
    res = global_stt_corrector.process_transcript("Connect me with Forge... actually no, Aria.")
    assert "Aria" in res["final_transcript"]

def test_vad_detection():
    import numpy as np
    silence = np.zeros(1000, dtype=np.int16).tobytes()
    assert global_audio_processor.detect_vad(silence) == False
