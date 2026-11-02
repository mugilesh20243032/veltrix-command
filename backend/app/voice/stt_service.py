import os
import logging
import asyncio
import tempfile
import time
from pathlib import Path
from typing import Dict, Any, Optional
import numpy as np

from backend.app.config import settings
from backend.app.voice.audio_processor import global_audio_processor
from backend.app.voice.stt_corrector import global_stt_corrector

logger = logging.getLogger(__name__)

# Controlled initial_prompt vocabulary to guide Whisper acoustic decoding
STT_INITIAL_PROMPT = (
    "Maya, Byte, Aria, Tara, Warren, Shield, Architect, Orbit, Forge, Echo, Luna, Nova, Pulse, Dev, Sentinel. "
    "LLM, LLMs, VRAM, RAM, system RAM, GPU, CPU, CUDA, GGUF, Q4_K_M, AWQ, EXL2, "
    "quantization, inference, latency, throughput, tokens per second, KV cache, context window, "
    "layer offloading, Ollama, PyTorch, TensorRT, Qdrant, Neo4j, LangGraph, Faster-Whisper."
)

class STTService:
    """
    Production Faster-Whisper Speech-To-Text (STT) Service.
    Supports GPU CUDA accelerated Whisper transcription, singleton model loading,
    audio preprocessing, VAD, initial_prompt technical vocabulary biasing,
    deterministic normalization, and telemetry logging.
    """
    _instance = None
    _model = None
    _loaded_model_info = {}

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super(STTService, cls).__new__(cls)
        return cls._instance

    def __init__(self):
        if not hasattr(self, "_initialized"):
            self.model_name = settings.STT_MODEL
            self.device = settings.STT_DEVICE if settings.ENV != "test" else "cpu"
            self.compute_type = settings.STT_COMPUTE_TYPE
            self.model_cache_dir = settings.STT_MODEL_CACHE_DIR
            self._initialized = True

    def _resolve_model_path(self) -> str:
        """Finds local downloaded model path or returns model ID."""
        candidate_paths = [
            Path(self.model_cache_dir) / self.model_name,
            Path(self.model_cache_dir) / "faster-distil-whisper-medium.en",
            Path(self.model_cache_dir) / "faster-whisper-small",
            Path("/models/stt") / self.model_name,
            Path("/models/stt") / "faster-distil-whisper-medium.en",
            Path("./models/stt") / "faster-distil-whisper-medium.en",
            Path("./models/stt") / "faster-whisper-small",
        ]
        for p in candidate_paths:
            if p.exists() and (p / "model.bin").exists():
                return str(p.resolve())
        
        # Fallback to model name if not in local cache
        return self.model_name

    def _ensure_cublas_compat(self):
        """Ensures CTranslate2 can resolve libcublas.so.12 in CUDA 13/WSL2 environments."""
        import os, subprocess, site
        try:
            import ctypes
            ctypes.CDLL("libcublas.so.12")
            return
        except Exception:
            pass

        try:
            for sp in site.getsitepackages():
                cu13_dir = os.path.join(sp, "nvidia", "cu13", "lib")
                cublas13 = os.path.join(cu13_dir, "libcublas.so.13")
                cublasLt13 = os.path.join(cu13_dir, "libcublasLt.so.13")
                if os.path.exists(cublas13):
                    for target_dir in ["/usr/lib/x86_64-linux-gnu", "/usr/local/lib"]:
                        t1 = os.path.join(target_dir, "libcublas.so.12")
                        t2 = os.path.join(target_dir, "libcublasLt.so.12")
                        try:
                            if not os.path.exists(t1):
                                os.symlink(cublas13, t1)
                            if not os.path.exists(t2):
                                os.symlink(cublasLt13, t2)
                            subprocess.run(["ldconfig"], check=False)
                        except Exception:
                            pass
                    break
        except Exception:
            pass

    def _load_model(self):
        """Loads Faster-Whisper model into memory/GPU once as a singleton."""
        if STTService._model is None:
            try:
                self._ensure_cublas_compat()
                from faster_whisper import WhisperModel
                import torch
                
                model_path = self._resolve_model_path()
                
                # Check CUDA device availability
                actual_device = self.device
                gpu_name = "N/A"
                if self.device == "cuda":
                    if not torch.cuda.is_available():
                        logger.warning("[STT SERVICE] CUDA requested but torch.cuda.is_available() is False. Falling back to CPU.")
                        actual_device = "cpu"
                        compute_type = "int8"
                    else:
                        gpu_name = torch.cuda.get_device_name(0)
                        compute_type = self.compute_type
                else:
                    actual_device = "cpu"
                    compute_type = "int8"

                logger.info("=" * 60)
                logger.info("[STT SERVICE] Initializing Local Faster-Whisper Model...")
                logger.info(f"  • STT MODEL:        {self.model_name}")
                logger.info(f"  • STT MODEL PATH:   {model_path}")
                logger.info(f"  • STT DEVICE:       {actual_device}")
                logger.info(f"  • STT COMPUTE TYPE: {compute_type}")
                logger.info(f"  • GPU NAME:         {gpu_name}")
                logger.info("=" * 60)

                STTService._model = WhisperModel(
                    model_path,
                    device=actual_device,
                    compute_type=compute_type,
                    cpu_threads=4 if actual_device == "cpu" else 0
                )
                STTService._loaded_model_info = {
                    "model": self.model_name,
                    "model_path": model_path,
                    "device": actual_device,
                    "compute_type": compute_type,
                    "gpu_name": gpu_name
                }
            except Exception as e:
                logger.error(f"[STT SERVICE] Error loading Faster-Whisper: {e}")
                # Fallback to CPU int8 if CUDA load fails
                try:
                    logger.info("[STT SERVICE] Attempting CPU int8 emergency fallback...")
                    from faster_whisper import WhisperModel
                    model_path = self._resolve_model_path()
                    STTService._model = WhisperModel(model_path, device="cpu", compute_type="int8", cpu_threads=4)
                    STTService._loaded_model_info = {
                        "model": self.model_name,
                        "model_path": model_path,
                        "device": "cpu",
                        "compute_type": "int8",
                        "gpu_name": "CPU Fallback"
                    }
                except Exception as cpu_err:
                    logger.error(f"[STT SERVICE] Critical: CPU fallback also failed: {cpu_err}")

    async def transcribe_audio_file(self, audio_bytes: bytes, filename: str = "audio.wav", session_id: str = "voice_session") -> Dict[str, Any]:
        """Transcribes incoming audio file bytes with VAD, contextual correction, and confidence scoring."""
        start_time = time.time()
        
        # 1. Preprocess Audio
        normalized_bytes = global_audio_processor.normalize_audio(audio_bytes)
        
        raw_text = ""
        language = "en"
        duration_seconds = 1.0
        confidence_score = 0.95

        # Determine suffix from magic bytes or filename
        suffix = ".wav"
        if audio_bytes.startswith(b'\x1aE\xdf\xa3') or (filename and filename.lower().endswith(".webm")):
            suffix = ".webm"
        elif audio_bytes.startswith(b'OggS') or (filename and filename.lower().endswith(".ogg")):
            suffix = ".ogg"
        elif audio_bytes.startswith(b'ID3') or (len(audio_bytes) >= 2 and audio_bytes[0] == 0xFF and (audio_bytes[1] & 0xE0) == 0xE0) or (filename and filename.lower().endswith(".mp3")):
            suffix = ".mp3"
        elif audio_bytes.startswith(b'RIFF') or (filename and filename.lower().endswith(".wav")):
            suffix = ".wav"
        elif filename and "." in filename:
            suffix = os.path.splitext(filename)[1] or ".wav"

        # Wrap raw PCM audio in a valid WAV header so libsndfile can decode it
        if suffix == ".wav" and not normalized_bytes.startswith(b'RIFF'):
            import io, wave
            try:
                wav_buf = io.BytesIO()
                with wave.open(wav_buf, 'wb') as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(16000)
                    wf.writeframes(normalized_bytes)
                normalized_bytes = wav_buf.getvalue()
            except Exception as e:
                logger.warning(f"[STT SERVICE] PCM WAV header wrap warning: {e}")

        try:
            self._load_model()
            if STTService._model:
                with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_file:
                    temp_file.write(normalized_bytes)
                    temp_path = temp_file.name

                try:
                    # Run Faster-Whisper with vocabulary biasing and tuned live parameters
                    segments, info = STTService._model.transcribe(
                        temp_path,
                        beam_size=5,
                        vad_filter=True,
                        vad_parameters=dict(
                            threshold=0.5,
                            min_speech_duration_ms=100,
                            max_speech_duration_s=float("inf"),
                            min_silence_duration_ms=400,
                            speech_pad_ms=200
                        ),
                        temperature=0.0,
                        no_speech_threshold=0.6,
                        log_prob_threshold=-1.0,
                        compression_ratio_threshold=2.4,
                        condition_on_previous_text=False
                    )
                    seg_list = list(segments)

                    duration_seconds = round(info.duration, 2) if info else 0.0
                    language = info.language if info else "en"

                    # 1. Check if VAD stripped all audio (silence / ambient noise / transient click)
                    if getattr(info, 'duration_after_vad', 1.0) == 0.0 or not seg_list:
                        logger.info("[STT SERVICE] VAD filtered out noise/silence (duration_after_vad=0.0). No speech detected.")
                        return {
                            "status": "rejected",
                            "reason": "no_speech_detected",
                            "raw_transcript": "",
                            "normalized_transcript": "",
                            "text": "",
                            "language": language,
                            "processing_ms": round((time.time() - start_time) * 1000, 2),
                            "confidence_score": 0.0,
                            "model": STTService._loaded_model_info.get("model", self.model_name),
                            "device": STTService._loaded_model_info.get("device", self.device),
                            "compute_type": STTService._loaded_model_info.get("compute_type", self.compute_type),
                            "duration_seconds": duration_seconds
                        }

                    raw_text = " ".join([segment.text for segment in seg_list]).strip()
                    probs = [s.avg_logprob for s in seg_list if hasattr(s, 'avg_logprob')]
                    confidence_score = min(1.0, max(0.4, float(np.exp(np.mean(probs))))) if probs else 0.5

                    # 2. Hallucination filter for silence artifacts (e.g. "thank you", "thanks for watching", single punctuation)
                    normalized_lower = raw_text.lower().strip(" .!?,-\"")
                    SILENCE_HALLUCINATIONS = {
                        "thank you", "thank you.", "thanks", "thanks for watching", "thanks for watching.",
                        "you", "bye", "bye.", "subscribe", "subtitles by", "amara.org", "so", "the",
                        "you're here", "you are here"
                    }

                    LEGITIMATE_COMMANDS = {"stop", "pause", "yes", "no", "hey maya", "hi maya", "hello maya", "status"}
                    is_known_hallucination = normalized_lower in SILENCE_HALLUCINATIONS
                    is_legitimate_command = normalized_lower in LEGITIMATE_COMMANDS

                    max_no_speech_prob = max([getattr(s, 'no_speech_prob', 0.0) for s in seg_list] + [0.0])
                    min_avg_logprob = min(probs) if probs else 0.0

                    if (
                        (is_known_hallucination and not is_legitimate_command and (max_no_speech_prob > 0.35 or confidence_score < 0.65 or min_avg_logprob < -0.9))
                        or (len(normalized_lower) <= 1 and not is_legitimate_command)
                        or (max_no_speech_prob > 0.65 and not is_legitimate_command)
                        or (min_avg_logprob < -1.4 and not is_legitimate_command)
                    ):
                        logger.warning(
                            f"[STT SERVICE] Rejected hallucination/noise transcript: '{raw_text}' "
                            f"(no_speech_prob={max_no_speech_prob:.2f}, avg_logprob={min_avg_logprob:.2f}, conf={confidence_score:.2f})"
                        )
                        return {
                            "status": "rejected",
                            "reason": "hallucination_or_noise",
                            "raw_transcript": "",
                            "normalized_transcript": "",
                            "text": "",
                            "language": language,
                            "processing_ms": round((time.time() - start_time) * 1000, 2),
                            "confidence_score": 0.0,
                            "model": STTService._loaded_model_info.get("model", self.model_name),
                            "device": STTService._loaded_model_info.get("device", self.device),
                            "compute_type": STTService._loaded_model_info.get("compute_type", self.compute_type),
                            "duration_seconds": duration_seconds
                        }
                finally:
                    if os.path.exists(temp_path):
                        try:
                            os.remove(temp_path)
                        except Exception:
                            pass
        except Exception as e:
            logger.error(f"[STT SERVICE] Whisper transcription error: {e}")
            raw_text = raw_text or ""

        # 2. Contextual & Technical Normalization (Preserves raw_transcript untouched)
        correction_res = global_stt_corrector.process_transcript(raw_text)
        normalized_text = correction_res["normalized_transcript"]
        
        processing_ms = round((time.time() - start_time) * 1000, 2)
        latency = round(time.time() - start_time, 3)

        model_info = STTService._loaded_model_info
        stt_model_name = model_info.get("model", self.model_name)
        stt_device_name = model_info.get("device", self.device)

        # Expose Structured Development Diagnostics Log
        logger.info(
            "\n" + "=" * 50 + "\n"
            "[STT DEBUG]\n"
            f"RAW:\n{raw_text}\n\n"
            f"NORMALIZED:\n{normalized_text}\n\n"
            f"MODEL:\n{stt_model_name}\n\n"
            f"DEVICE:\n{stt_device_name}\n\n"
            f"PROCESSING_MS:\n{processing_ms}\n"
            + "=" * 50
        )

        # 4. Save Telemetry Log into Database
        try:
            from backend.app.main import get_db_session
            from backend.app.models.entities import STTTelemetry
            with get_db_session() as session:
                telem = STTTelemetry(
                    session_id=session_id,
                    audio_duration_seconds=duration_seconds,
                    stt_latency_seconds=latency,
                    raw_transcript=raw_text,
                    corrected_transcript=normalized_text,
                    confidence_score=confidence_score,
                    correction_applied=correction_res.get("correction_applied", False),
                    original_entity=raw_text if correction_res.get("correction_applied") else None,
                    corrected_entity=normalized_text if correction_res.get("correction_applied") else None,
                    stt_provider=f"faster-whisper-{model_info.get('device', 'cpu')}"
                )
                session.add(telem)
                session.commit()
        except Exception as telem_err:
            logger.warning(f"[STT SERVICE] Telemetry logging deferred: {telem_err}")

        return {
            "status": "success",
            "raw_transcript": raw_text,
            "normalized_transcript": normalized_text,
            "text": normalized_text,
            "language": language,
            "processing_ms": processing_ms,
            "confidence_score": round(confidence_score, 2),
            "confidence_level": confidence_score,
            "correction_applied": correction_res.get("correction_applied", False),
            "model": model_info.get("model", self.model_name),
            "device": model_info.get("device", self.device),
            "compute_type": model_info.get("compute_type", self.compute_type),
            "duration_seconds": duration_seconds,
            "latency_seconds": latency
        }

global_stt_service = STTService()
