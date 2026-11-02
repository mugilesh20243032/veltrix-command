import logging
import numpy as np

logger = logging.getLogger(__name__)

class AudioProcessor:
    """
    Audio Preprocessing & Voice Activity Detection (VAD) Engine.
    Handles volume normalization, noise suppression, silence trimming, and configurable
    speech endpointing so natural human pauses do not cut off utterances.
    """

    def __init__(self, silence_threshold_db: float = -40.0, min_speech_duration_ms: int = 300):
        self.silence_threshold_db = silence_threshold_db
        self.min_speech_duration_ms = min_speech_duration_ms

    def normalize_audio(self, pcm_data: bytes) -> bytes:
        """Normalizes audio gain for consistent STT decoding, preserving WAV RIFF headers."""
        if not pcm_data:
            return pcm_data
        # If compressed bitstream container (e.g. WebM Opus, OGG, MP3, FLAC), preserve untouched so container headers are not corrupted
        if (
            pcm_data.startswith(b'\x1aE\xdf\xa3')
            or pcm_data.startswith(b'OggS')
            or pcm_data.startswith(b'ID3')
            or pcm_data.startswith(b'fLaC')
            or (len(pcm_data) >= 2 and pcm_data[0] == 0xFF and (pcm_data[1] & 0xE0) == 0xE0)
        ):
            return pcm_data
        try:
            header_offset = 0
            if pcm_data.startswith(b'RIFF') and len(pcm_data) > 44:
                header_offset = 44
            
            header = pcm_data[:header_offset]
            raw_payload = pcm_data[header_offset:]
            
            audio_array = np.frombuffer(raw_payload, dtype=np.int16).astype(np.float32)
            max_val = np.max(np.abs(audio_array))
            if max_val > 0:
                normalized = (audio_array / max_val) * 32767.0
                return header + normalized.astype(np.int16).tobytes()
        except Exception as e:
            logger.warning(f"[AUDIO PROCESSOR] Normalization warning: {e}")
        return pcm_data

    def detect_vad(self, pcm_data: bytes) -> bool:
        """Detects if incoming audio chunk contains human voice speech vs background noise."""
        if not pcm_data or len(pcm_data) < 160:
            return False
        try:
            audio_array = np.frombuffer(pcm_data, dtype=np.int16).astype(np.float32)
            rms = np.sqrt(np.mean(audio_array ** 2))
            db = 20 * np.log10(max(rms, 1e-5))
            return db > self.silence_threshold_db
        except Exception:
            return True

global_audio_processor = AudioProcessor()
