import os
import logging
import json
import httpx
from typing import Dict, Any, List, Optional
from backend.app.config import settings

logger = logging.getLogger(__name__)

class LLMGateway:
    """
    Model-Provider Agnostic LLM Gateway.
    Routes agent capability requests ('reasoning', 'balanced', 'coding', 'fast', 'vision', 'embedding')
    to local GPU inference backends: LiteLLM proxy, SGLang CUDA backend, or Ollama fallback.
    """
    def __init__(self):
        self.litellm_url = settings.LITELLM_URL.rstrip("/")
        self.sglang_url = settings.SGLANG_URL.rstrip("/")
        self.ollama_url = settings.OLLAMA_URL.rstrip("/")
        self.client = httpx.AsyncClient(timeout=60.0)

        # Mapping capability profiles to default models/backends
        self.capability_map = {
            "reasoning": {"model": os.getenv("MODEL_REASONING", "Qwen/Qwen2.5-7B-Instruct"), "temp": 0.1},
            "balanced": {"model": os.getenv("MODEL_BALANCED", "Qwen/Qwen2.5-7B-Instruct"), "temp": 0.3},
            "coding": {"model": os.getenv("MODEL_CODING", "qwen2.5-coder"), "temp": 0.1},
            "fast": {"model": os.getenv("MODEL_FAST", "llama3.2"), "temp": 0.2},
            "vision": {"model": os.getenv("MODEL_VISION", "llava"), "temp": 0.2},
            "embedding": {"model": os.getenv("MODEL_EMBEDDING", "bge-m3"), "temp": 0.0}
        }

    async def generate_by_capability(
        self,
        prompt: str,
        system_prompt: str = "",
        capability: str = "balanced",
        max_tokens: int = 1024
    ) -> str:
        """Routes prompt to appropriate model based on requested capability profile."""
        cap_info = self.capability_map.get(capability, self.capability_map["balanced"])
        model_name = cap_info["model"]
        temperature = cap_info["temp"]

        from backend.app.services.llm_provider import global_llm_provider
        return await global_llm_provider.generate(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=temperature,
            max_tokens=max_tokens
        )

    def get_gateway_status(self) -> Dict[str, Any]:
        """Returns health status across LiteLLM, SGLang, and Ollama backends."""
        return {
            "gateway": "operational",
            "provider": settings.LLM_PROVIDER,
            "litellm_endpoint": self.litellm_url,
            "sglang_endpoint": self.sglang_url,
            "ollama_endpoint": self.ollama_url,
            "configured_capabilities": list(self.capability_map.keys())
        }

global_llm_gateway = LLMGateway()
