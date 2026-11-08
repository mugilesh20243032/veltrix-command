"""Local text embeddings for agent memory.

Open-source, CPU-capable, no API key: fastembed (ONNX) with BAAI/bge-small-en-v1.5 (384-d).
The provider is optional. When it is missing or fails to load, callers must fall back to
non-semantic behaviour and say so; they must never fabricate vectors.
"""
import logging
import threading
from typing import List, Optional, Protocol

logger = logging.getLogger(__name__)

DEFAULT_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
EMBEDDING_DIM = 384


class EmbeddingProvider(Protocol):
    name: str
    dim: int

    def embed(self, texts: List[str]) -> List[List[float]]: ...


class FastEmbedProvider:
    """Lazy-loading fastembed wrapper. The model is downloaded and cached on first use."""

    dim = EMBEDDING_DIM

    def __init__(self, model_name: str = DEFAULT_EMBEDDING_MODEL, cache_dir: Optional[str] = None):
        self.name = f"fastembed:{model_name}"
        self._model_name = model_name
        self._cache_dir = cache_dir
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding  # imported lazily: optional dependency
                self._model = TextEmbedding(model_name=self._model_name, cache_dir=self._cache_dir)
        return self._model

    def embed(self, texts: List[str]) -> List[List[float]]:
        model = self._load()
        return [vec.tolist() for vec in model.embed(texts)]


_provider: Optional[EmbeddingProvider] = None
_provider_checked = False


def get_embedding_provider() -> Optional[EmbeddingProvider]:
    """Return the process-wide provider, or None if embeddings are unavailable."""
    global _provider, _provider_checked
    if _provider_checked:
        return _provider
    _provider_checked = True
    try:
        import fastembed  # noqa: F401
        import os
        from backend.app.config import settings
        # Persist the model on the mounted models volume; fastembed's default is a temp dir.
        _provider = FastEmbedProvider(cache_dir=os.path.join(settings.MODELS_DIR, "fastembed"))
    except Exception as exc:  # ImportError or broken install
        logger.warning("Embeddings unavailable (%s). Memory search will fall back to recency.", exc)
        _provider = None
    return _provider


def set_embedding_provider(provider: Optional[EmbeddingProvider]) -> None:
    """Override the provider (used by tests and by deployments with a different backend)."""
    global _provider, _provider_checked
    _provider, _provider_checked = provider, True


def embedding_status() -> dict:
    """What the memory layer can embed with right now (does not load a model)."""
    provider = get_embedding_provider()
    if provider is None:
        return {"available": False, "name": None, "loaded": False, "dim": None}
    return {
        "available": True,
        "name": provider.name,
        "loaded": getattr(provider, "_model", True) is not None,
        "dim": provider.dim,
    }
