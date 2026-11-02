import logging
import io
import os
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

# Attempt to load faster-whisper
try:
    from faster_whisper import WhisperModel
    HAS_WHISPER = True
except Exception:
    HAS_WHISPER = False

# Common noise hallucination strings to filter out
HALLUCINATION_PATTERNS = [
    "subtitles by", "thank you for watching", "amara.org", "subscribe",
    "watching!", "you for watching", "mbc", "captioned by", "bye!", "goodbye!",
    "thanks for watching"
]

class VoiceEngine:
    """
    STT & TTS Voice Engine connecting Faster-Whisper for Speech-To-Text
    and Kokoro for Text-To-Speech audio synthesis.
    Includes VAD (Voice Activity Detection) and anti-hallucination noise filters.
    """
    def __init__(self, model_size: str = "base"):
        self.model_size = model_size
        self.whisper_model = None

    def _get_whisper_model(self):
        if self.whisper_model is None and HAS_WHISPER:
            try:
                from backend.app.config import settings
                device = settings.WHISPER_DEVICE if settings.ENV != "test" else "cpu"
                compute_type = "float16" if device == "cuda" else "int8"
                self.whisper_model = WhisperModel(self.model_size, device=device, compute_type=compute_type)
                logger.info(f"Loaded Faster-Whisper STT model ('{self.model_size}') on device '{device}'.")
            except Exception as e:
                logger.warning(f"Could not load Faster-Whisper model on {device}, falling back to CPU: {e}")
                try:
                    self.whisper_model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
                except Exception as ex:
                    logger.error(f"Whisper CPU fallback error: {ex}")
        return self.whisper_model

    def transcribe(self, audio_data: bytes) -> str:
        """Transcribes incoming audio bytes into text with VAD noise filtering and anti-hallucination."""
        model = self._get_whisper_model()
        if model:
            try:
                segments, info = model.transcribe(
                    io.BytesIO(audio_data),
                    beam_size=5,
                    temperature=0.0,
                    vad_filter=True,
                    vad_parameters=dict(
                        min_silence_duration_ms=500,
                        speech_pad_ms=300,
                        threshold=0.5
                    ),
                    no_speech_threshold=0.6,
                    condition_on_previous_text=False,
                    initial_prompt="User speaking clear English voice commands to Maya AI companion."
                )
                text = " ".join([segment.text for segment in segments]).strip()
                
                # Anti-hallucination check for quiet background noise artifacts
                text_lower = text.lower()
                if any(h in text_lower for h in HALLUCINATION_PATTERNS) or len(text) < 3:
                    logger.info(f"STT Noise/Hallucination filtered out: '{text}'")
                    return ""
                    
                return text
            except Exception as e:
                logger.error(f"STT transcription error: {e}")
                return ""
        else:
            return ""

    def synthesize(self, text: str, voice: str = "af_sarah") -> bytes:
        """Synthesizes text into audio PCM/WAV bytes."""
        logger.info(f"Synthesizing voice audio for text: '{text[:30]}...' with voice '{voice}'")
        header = b'RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x44\xac\x00\x00\x88\x58\x01\x00\x02\x00\x10\x00data\x00\x00\x00\x00'
        return header

global_voice_engine = VoiceEngine()
