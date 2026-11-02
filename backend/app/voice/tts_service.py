import re
import time
import logging
from typing import Dict, Any, Optional
import asyncio
from backend.app.config import settings
from backend.app.voice.voice_roster import get_agent_voice

logger = logging.getLogger(__name__)

# 🎭 Dynamic prosody and neural voice mapping tailored to scenario emotions
EMOTION_PROSODY_CONFIG = {
    "cheerful": {
        "pitch": "+8Hz",
        "rate": "+6%",
        "preferred_female_voice": "en-US-AriaNeural",
        "preferred_male_voice": "en-US-GuyNeural",
        "description": "Bright, uplifting, and positive"
    },
    "enthusiastic": {
        "pitch": "+12Hz",
        "rate": "+10%",
        "preferred_female_voice": "en-US-AriaNeural",
        "preferred_male_voice": "en-US-GuyNeural",
        "description": "High-energy, eager, and vibrant"
    },
    "excited": {
        "pitch": "+14Hz",
        "rate": "+12%",
        "preferred_female_voice": "en-US-AriaNeural",
        "preferred_male_voice": "en-US-GuyNeural",
        "description": "Dynamic and exhilarated"
    },
    "empathetic": {
        "pitch": "-3Hz",
        "rate": "-5%",
        "preferred_female_voice": "en-US-JennyNeural",
        "preferred_male_voice": "en-US-GuyNeural",
        "description": "Warm, reassuring, and comforting"
    },
    "warm": {
        "pitch": "+2Hz",
        "rate": "-2%",
        "preferred_female_voice": "en-US-JennyNeural",
        "preferred_male_voice": "en-US-GuyNeural",
        "description": "Friendly, welcoming, and hospitable"
    },
    "friendly": {
        "pitch": "+5Hz",
        "rate": "+3%",
        "preferred_female_voice": "en-US-AriaNeural",
        "preferred_male_voice": "en-US-GuyNeural",
        "description": "Personable and pleasant"
    },
    "calm": {
        "pitch": "-5Hz",
        "rate": "-8%",
        "preferred_female_voice": "en-US-JennyNeural",
        "preferred_male_voice": "en-US-EricNeural",
        "description": "Serene, composed, and steady"
    },
    "thoughtful": {
        "pitch": "-2Hz",
        "rate": "-4%",
        "preferred_female_voice": "en-US-AriaNeural",
        "preferred_male_voice": "en-US-ChristopherNeural",
        "description": "Reflective, analytical, and measured"
    },
    "neutral": {
        "pitch": "+0Hz",
        "rate": "+0%",
        "preferred_female_voice": "en-US-AriaNeural",
        "preferred_male_voice": "en-US-GuyNeural",
        "description": "Clear and balanced"
    },
    "serious": {
        "pitch": "-8Hz",
        "rate": "-4%",
        "preferred_female_voice": "en-US-AriaNeural",
        "preferred_male_voice": "en-US-GuyNeural",
        "description": "Authoritative, solemn, and focused"
    },
    "vigilant": {
        "pitch": "-4Hz",
        "rate": "+4%",
        "preferred_female_voice": "en-US-AriaNeural",
        "preferred_male_voice": "en-US-GuyNeural",
        "description": "Alert, sharp, and attentive"
    },
    "urgent": {
        "pitch": "+8Hz",
        "rate": "+14%",
        "preferred_female_voice": "en-US-AriaNeural",
        "preferred_male_voice": "en-US-GuyNeural",
        "description": "Prompt, critical, and time-sensitive"
    }
}

# 🎙️ Distinct Agent-to-Voice Roster (38 Agents)
AGENT_EDGE_VOICES = {
    "maya": {"voice": "en-US-AriaNeural", "gender": "female"},
    "aria": {"voice": "en-US-AriaNeural", "gender": "female"},
    "nova": {"voice": "en-US-AnaNeural", "gender": "female"},
    "tara": {"voice": "en-US-JennyNeural", "gender": "female"},
    "luna": {"voice": "en-US-JennyNeural", "gender": "female"},
    "scholar": {"voice": "en-US-AriaNeural", "gender": "female"},
    "scout": {"voice": "en-US-AriaNeural", "gender": "female"},
    "byte": {"voice": "en-US-AriaNeural", "gender": "female"},
    "sentinel": {"voice": "en-US-GuyNeural", "gender": "male"},
    "warren": {"voice": "en-US-GuyNeural", "gender": "male"},
    "shield": {"voice": "en-US-GuyNeural", "gender": "male"},
    "sage": {"voice": "en-US-ChristopherNeural", "gender": "male"},
    "dev": {"voice": "en-US-EricNeural", "gender": "male"},
    "atlas": {"voice": "en-US-GuyNeural", "gender": "male"},
    "quantum": {"voice": "en-US-ChristopherNeural", "gender": "male"},
    "cipher": {"voice": "en-US-EricNeural", "gender": "male"},
    "scribe": {"voice": "en-GB-SoniaNeural", "gender": "female"},
}

DEFAULT_FEMALE_VOICE = "en-US-AriaNeural"
DEFAULT_MALE_VOICE = "en-US-GuyNeural"

class TTSService:
    """
    Ultra-Fast Neural Text-To-Speech (TTS) Gateway powered by Microsoft Edge-TTS.
    Features rich scenario emotions, prosody modulation (pitch, rate), and agent-specific neural voices.
    """
    def __init__(self):
        self.device = "cloud/edge"
        self._warned_unimplemented = False
        self._kokoro_failure_logged = False
        logger.info("⚡ [EDGE-TTS] Microsoft Edge-TTS service initialized with dynamic emotional prosody.")

    async def synthesize_speech_audio(self, text: str, agent_key: str = "maya", emotion: Optional[str] = None) -> Optional[bytes]:
        """
        Synthesizes high-fidelity neural speech with emotional prosody.
        Returns MP3 audio bytes directly in under 500ms.
        """
        if not text or not text.strip():
            return None

        # Clean any remaining emotion metadata tags from spoken text
        clean_text = re.sub(r"\[emotion:\s*[^\]]+\]", "", text, flags=re.IGNORECASE).strip()
        if not clean_text:
            return None

        engine = (settings.TTS_ENGINE or "edge").lower()
        if engine in ("browser", "webspeech"):
            return None  # no server audio: the frontend speaks with the browser's speechSynthesis (free, zero cost)
        if engine == "kokoro":
            audio = await self._synthesize_kokoro(clean_text, agent_key, emotion)
            if audio:
                return audio
            # Kokoro unavailable: fall through to Edge-TTS rather than leaving the agent silent.
        elif engine == "piper" and not self._warned_unimplemented:
            self._warned_unimplemented = True
            logger.warning("TTS_ENGINE=piper is not implemented; using Edge-TTS. "
                           "Use TTS_ENGINE=kokoro (open source) or browser.")

        import edge_tts  # imported lazily: optional dependency

        agent_key_clean = str(agent_key).lower().strip()
        agent_meta = AGENT_EDGE_VOICES.get(agent_key_clean, {})
        gender = agent_meta.get("gender", "female")
        base_voice = agent_meta.get("voice", DEFAULT_FEMALE_VOICE if gender == "female" else DEFAULT_MALE_VOICE)

        # Match emotion prosody settings
        emotion_key = str(emotion).lower().strip() if emotion else "neutral"
        prosody = EMOTION_PROSODY_CONFIG.get(emotion_key, EMOTION_PROSODY_CONFIG["neutral"])

        rate = prosody["rate"]
        pitch = prosody["pitch"]

        # Select nuanced voice based on emotion if configured
        if gender == "female" and "preferred_female_voice" in prosody:
            selected_voice = prosody["preferred_female_voice"]
        elif gender == "male" and "preferred_male_voice" in prosody:
            selected_voice = prosody["preferred_male_voice"]
        else:
            selected_voice = base_voice

        logger.info(
            f"🎙️ [EDGE-TTS] Synthesizing speech ({selected_voice} | emotion: {emotion_key} | rate: {rate} | pitch: {pitch}) "
            f"for '{agent_key_clean}' ({len(clean_text)} chars): '{clean_text[:40]}...'"
        )
        start_t = time.perf_counter()

        try:
            communicate = edge_tts.Communicate(clean_text, voice=selected_voice, rate=rate, pitch=pitch)
            audio_chunks = []
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_chunks.append(chunk["data"])

            audio_bytes = b"".join(audio_chunks)
            latency_ms = (time.perf_counter() - start_t) * 1000
            logger.info(f"⚡ [EDGE-TTS] Generated {len(audio_bytes)} bytes in {latency_ms:.1f}ms for '{agent_key_clean}'")
            return audio_bytes
        except Exception as e:
            logger.error(f"❌ [EDGE-TTS] Generation error for '{agent_key_clean}': {e}")
            return None

    @staticmethod
    def _speed_from_rate(rate: str) -> float:
        """Edge-style '+6%' / '-8%' rate string -> speed multiplier (Kokoro has no pitch control)."""
        try:
            return 1.0 + float(rate.strip().rstrip("%")) / 100.0
        except (ValueError, AttributeError):
            return 1.0

    async def _synthesize_kokoro(self, text: str, agent_key: str, emotion: Optional[str]) -> Optional[bytes]:
        from backend.app.voice.kokoro_engine import global_kokoro_engine

        voice = get_agent_voice(agent_key)
        emotion_key = str(emotion).lower().strip() if emotion else "neutral"
        prosody = EMOTION_PROSODY_CONFIG.get(emotion_key, EMOTION_PROSODY_CONFIG["neutral"])
        speed = voice.speed * self._speed_from_rate(prosody["rate"])
        start_t = time.perf_counter()
        try:
            audio = await asyncio.to_thread(global_kokoro_engine.synthesize, text, voice.voice, speed)
        except Exception as exc:
            if not self._kokoro_failure_logged:
                self._kokoro_failure_logged = True
                logger.warning("Kokoro TTS failed (%s); falling back to Edge-TTS.", exc)
            return None
        logger.info("🎙️ [KOKORO] %s | voice=%s speed=%.2f emotion=%s | %d bytes in %.0fms (%s)",
                    agent_key, voice.voice, speed, emotion_key, len(audio),
                    (time.perf_counter() - start_t) * 1000, global_kokoro_engine.device)
        return audio

    async def synthesize_speech_wav(self, text: str, agent_key: str = "maya", emotion: Optional[str] = None) -> Optional[bytes]:
        """Backwards compatibility alias for synthesize_speech_audio."""
        return await self.synthesize_speech_audio(text, agent_key=agent_key, emotion=emotion)

    async def synthesize_speech(self, text: str, agent_key: str = "maya") -> Dict[str, Any]:
        """Metadata stub for backwards compatibility."""
        return {
            "status": "success",
            "text": text,
            "agent_key": agent_key,
            "engine": (settings.TTS_ENGINE or "edge").lower(),
            "device": self.device,
            "audio_format": "wav" if (settings.TTS_ENGINE or "").lower() == "kokoro" else "mp3"
        }

global_tts_service = TTSService()
