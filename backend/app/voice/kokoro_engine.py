"""Kokoro-82M text-to-speech (Apache-2.0, open weights) running on CUDA, with CPU fallback.

One shared KModel serves every agent voice; a KPipeline per accent ('a' American, 'b' British) does
text-to-phoneme. Synthesis is blocking, so callers run `synthesize` in a worker thread. Access is
serialized with a lock: the GPU is shared with speech recognition and the LLM.
"""
import io
import logging
import threading
from typing import Dict, Optional

import numpy as np

from backend.app.config import settings

logger = logging.getLogger(__name__)

REPO_ID = "hexgrad/Kokoro-82M"
SAMPLE_RATE = 24000


class KokoroUnavailable(RuntimeError):
    """Kokoro cannot be used (package/model missing or load failed). Callers should fall back."""


class KokoroEngine:
    def __init__(self, repo_id: str = REPO_ID, device: Optional[str] = None):
        self.repo_id = repo_id
        self._requested_device = device
        self.device = "unloaded"
        self._model = None
        self._pipelines: Dict[str, object] = {}
        self._lock = threading.Lock()

    # -- loading ----------------------------------------------------------------------------

    def _pick_device(self) -> str:
        try:
            import torch
        except ImportError as exc:
            raise KokoroUnavailable(f"torch not installed: {exc}") from exc
        want = (self._requested_device or "cuda").lower()
        return "cuda" if want.startswith("cuda") and torch.cuda.is_available() else "cpu"

    def _load(self, device: str) -> None:
        try:
            from kokoro import KModel
        except Exception as exc:
            raise KokoroUnavailable(f"kokoro package not available: {exc}") from exc
        try:
            self._model = KModel(repo_id=self.repo_id).to(device).eval()
        except Exception as exc:
            raise KokoroUnavailable(f"could not load {self.repo_id} on {device}: {exc}") from exc
        self._pipelines.clear()
        self.device = device
        logger.info("Kokoro-82M loaded on %s.", device)

    def _ensure_loaded(self) -> None:
        if self._model is None:
            self._load(self._pick_device())

    def _pipeline(self, lang_code: str):
        if lang_code not in self._pipelines:
            from kokoro import KPipeline
            self._pipelines[lang_code] = KPipeline(lang_code=lang_code, repo_id=self.repo_id, model=self._model)
        return self._pipelines[lang_code]

    # -- synthesis --------------------------------------------------------------------------

    def _render(self, text: str, voice: str, speed: float) -> np.ndarray:
        pipeline = self._pipeline(voice[0])
        pieces = []
        for result in pipeline(text, voice=voice, speed=speed, split_pattern=r"\n+"):
            if result.audio is not None:
                pieces.append(result.audio.detach().cpu().numpy())
        if not pieces:
            raise KokoroUnavailable("Kokoro produced no audio")
        return np.concatenate(pieces)

    def synthesize(self, text: str, voice: str, speed: float = 1.0) -> bytes:
        """Return 16-bit mono WAV bytes (24 kHz) for `text` spoken in `voice` (a name or 'a,b' blend)."""
        import soundfile as sf

        speed = float(min(max(speed, 0.7), 1.3))
        with self._lock:
            self._ensure_loaded()
            try:
                audio = self._render(text, voice, speed)
            except RuntimeError as exc:
                # CUDA out-of-memory / device errors: the GPU is shared, so retry once on CPU.
                if self.device == "cuda" and "cuda" in str(exc).lower():
                    logger.warning("Kokoro CUDA error (%s); reloading on CPU.", exc)
                    self._model = None
                    self._load("cpu")
                    audio = self._render(text, voice, speed)
                else:
                    raise
        buf = io.BytesIO()
        sf.write(buf, audio, SAMPLE_RATE, format="WAV", subtype="PCM_16")
        return buf.getvalue()

    def warmup(self) -> bool:
        """Load the model and run one tiny synthesis so the first real request is fast.
        Returns False (never raises) if Kokoro is unavailable."""
        try:
            self.synthesize("Ready.", "af_heart", 1.0)
            return True
        except Exception as exc:
            logger.warning("Kokoro warm-up skipped: %s", exc)
            return False


global_kokoro_engine = KokoroEngine(device=settings.TTS_DEVICE)
