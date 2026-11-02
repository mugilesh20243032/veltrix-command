import logging
from typing import Dict, List

logger = logging.getLogger(__name__)

# Phonetic STT Misrecognition Patterns for Agents
AGENT_PHONETIC_MAP: Dict[str, List[str]] = {
    "aria": ["arya", "area", "ariah", "ariya", "ari", "airia"],
    "forge": ["forj", "forage", "george", "fourge"],
    "maya": ["myah", "mya", "maia", "mayaa"],
    "warren": ["warrin", "warrant", "warren"],
    "tara": ["terra", "tarah", "tara"],
    "shield": ["sheild", "shield"],
    "dev": ["devon", "devin", "dev"],
    "sonic": ["sonik", "sonick", "sonic"],
    "phoenix": ["fenix", "phenix", "phoenix"],
    "atlas": ["atlass", "atlus", "atlas"]
}

# Technical Vocabulary Map
TECHNICAL_VOCABULARY = [
    "LLM", "RAG", "LangGraph", "LangChain", "CUDA", "Docker", "Kubernetes",
    "FastAPI", "WebRTC", "WebSockets", "Redis", "MongoDB", "Qdrant", "PyTorch",
    "Transformers", "Gemini", "GPT", "Claude", "Ollama", "vLLM", "NVIDIA", "GPU",
    "STT", "TTS", "MCP", "API", "Python", "TypeScript"
]

class VoiceVocabulary:
    """
    Dynamic Agent Phonetic & Technical Vocabulary Dictionary.
    Provides phonetic lookup tables to correct raw STT transcripts.
    """

    @staticmethod
    def resolve_agent_phonetic(word: str) -> str:
        w_clean = word.strip().lower()
        for agent_key, variants in AGENT_PHONETIC_MAP.items():
            if w_clean == agent_key or w_clean in variants:
                return agent_key
        return word

global_voice_vocabulary = VoiceVocabulary()
