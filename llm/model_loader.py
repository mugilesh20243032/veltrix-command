import os
import logging
from langchain_community.llms import LlamaCpp
from langchain_core.language_models.llms import BaseLLM
from typing import Dict

logger = logging.getLogger(__name__)

# Base directory where model files are mapped in Docker
MODELS_DIR = os.getenv("MODELS_DIR", "/models")

# We can define model presets. The system will auto-download them manually or assume they exist.
MODEL_PATHS = {
    "planner": os.path.join(MODELS_DIR, "Qwen3.5-9B-Instruct-Q4_K_M.gguf"),
    "lightweight": os.path.join(MODELS_DIR, "phi-3-mini-4k-instruct-q4.gguf")
}

class ModelLoader:
    """
    Handles local loading of GGUF models via llama-cpp-python.
    Utilizes CPU offloading by keeping active layers in the RTX 3050's 4GB VRAM
    and shifting the rest to the 32GB System RAM.
    """
    def __init__(self):
        self.active_models: Dict[str, BaseLLM] = {}
        
        # GPU constraints
        self.max_gpu_layers = 20 # Adjust this based on 4GB VRAM limit and model size
        self.n_batch = 512
        self.n_ctx = 4096

    def load_model(self, model_key: str, temperature: float = 0.7) -> BaseLLM:
        """
        Loads a GGUF model if not already loaded, returning a LangChain compatible LLM.
        """
        if model_key not in MODEL_PATHS:
            raise ValueError(f"Unknown model key: {model_key}. Available: {list(MODEL_PATHS.keys())}")
            
        model_path = MODEL_PATHS[model_key]
        
        if not os.path.exists(model_path):
            raise FileNotFoundError(f"Model file not found at {model_path}. Ensure the volume is mounted correctly.")
            
        config_key = f"{model_key}_{temperature}"
        
        if config_key in self.active_models:
            return self.active_models[config_key]
            
        logger.info(f"Loading local LLM '{model_key}' from {model_path} with GPU offloading...")
        
        try:
            llm = LlamaCpp(
                model_path=model_path,
                n_gpu_layers=self.max_gpu_layers,
                n_batch=self.n_batch,
                n_ctx=self.n_ctx,
                f16_kv=True,
                verbose=False,
                temperature=temperature,
                max_tokens=2048
            )
            self.active_models[config_key] = llm
            return llm
            
        except Exception as e:
            logger.error(f"Failed to load model {model_key}: {str(e)}")
            raise

    def unload_model(self, model_key: str):
        """
        Removes a model from memory to free VRAM.
        """
        keys_to_remove = [k for k in self.active_models.keys() if k.startswith(model_key)]
        for k in keys_to_remove:
            del self.active_models[k]
            logger.info(f"Unloaded model {k} from memory.")

# Default global instance
global_model_loader = ModelLoader()

def get_llm(model_key: str = "planner", temperature: float = 0.7) -> BaseLLM:
    """Global helper to retrieve an LLM instance."""
    return global_model_loader.load_model(model_key, temperature)
