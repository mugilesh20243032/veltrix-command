import re
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

# Controlled Agent Phonetic Map for Contextual Handoffs
AGENT_PHONETIC_VARIANTS: Dict[str, list[str]] = {
    "byte": ["byte", "bite", "bight", "bytes", "bites"],
    "aria": ["aria", "arya", "ariah", "ariya", "airia"],
    "tara": ["tara", "terra", "tarah", "taraa"],
    "warren": ["warren", "woren", "warrant", "varan", "varen"],
    "shield": ["shield", "sheild", "sheeld", "shields"],
    "maya": ["maya", "maia", "mya", "myah", "mayaa", "mayana"],
    "orbit": ["orbit", "orbet", "orbits"],
    "architect": ["architect", "artitect", "architec"],
    "forge": ["forge", "forj", "4ge", "fourge"],
    "arjun": ["arjun", "arjoon"],
    "pulse": ["pulse", "puls"]
}

# Technical Terminology Normalization Map (Acoustic / Speech Corrections)
TECHNICAL_PHONETIC_REPLACEMENTS = [
    # VRAM & RAM
    (r"\b(?:v-rom|v\s*rom|vrom|v-zam|v\s*zam|vzam|v-zam\?)\b", "VRAM", re.IGNORECASE),
    (r"\b(?:veeram|v\s*ram|v-ram|virtual\s+ram)\b", "VRAM", re.IGNORECASE),
    (r"\b(?:system\s+run|system\s+rom)\b", "system RAM", re.IGNORECASE),
    
    # CUDA
    (r"\b(?:coda\s+availability|coda\s+available)\b", "CUDA availability", re.IGNORECASE),
    
    # LLM & AI Terminology
    (r"\b(?:el\s+el\s+em|l\s+l\s+m|l\s*m\s*m)\b", "LLM", re.IGNORECASE),
    (r"\b(?:lodge\s+language\s+model|large\s+language\s+models?)\b", "Large Language Model", re.IGNORECASE),
    (r"\b(?:q\s+four\s+k\s+m|q4km|q\s*4\s*k\s*m)\b", "Q4_K_M", re.IGNORECASE),
    (r"\b(?:g\s+g\s+u\s+f|g\s*g\s*u\s*f)\b", "GGUF", re.IGNORECASE),
    (r"\b(?:a\s+w\s+q|a\s*w\s*q)\b", "AWQ", re.IGNORECASE),
    (r"\b(?:k\s+v\s+cache|key\s+value\s+cache|k\s*v\s*cache)\b", "KV cache", re.IGNORECASE),
    (r"\b(?:faster\s+whisper)\b", "Faster-Whisper", re.IGNORECASE),
    (r"\b(?:lang\s+graph)\b", "LangGraph", re.IGNORECASE),
]

HANDOFF_PREFIX_PATTERN = re.compile(
    r"\b(?:connect(?:\s+me)?\s+(?:to|with)|switch(?:\s+me)?\s+to|talk\s+to|speak\s+(?:to|with)|chat\s+with|transfer\s+to|put\s+me\s+through\s+to|handoff\s+to|route\s+to|bring\s+in|get\s+back\s+to|back\s+to|return\s+to)\s+([a-zA-Z0-9_-]+)",
    re.IGNORECASE
)

class ContextualSTTCorrector:
    """
    Deterministic STT Normalization & Contextual Phonetic Correction Layer.
    Preserves raw_transcript verbatim and produces a safe normalized_transcript.
    """

    @staticmethod
    def normalize_technical_terms(text: str) -> str:
        """Corrects acoustic misrecognitions of technical AI/hardware terminology."""
        normalized = text
        for pattern, replacement, flags in TECHNICAL_PHONETIC_REPLACEMENTS:
            normalized = re.sub(pattern, replacement, normalized, flags=flags)
        return normalized

    @staticmethod
    def normalize_contextual_agent_names(text: str) -> str:
        """
        Normalizes phonetic agent names ONLY when context indicates an agent switch/handoff,
        preventing false positives on ordinary words like 'bite', 'bitten', 'by', 'orbit'.
        """
        def replace_handoff_match(m):
            full_prefix_phrase = m.group(0)
            target_word = m.group(1).lower().strip()
            
            for canonical_agent, aliases in AGENT_PHONETIC_VARIANTS.items():
                if target_word in aliases:
                    # Replace just the target word at the end of the matched prefix
                    return full_prefix_phrase[:-len(m.group(1))] + canonical_agent.capitalize()
            return full_prefix_phrase

        # Apply handoff-specific regex substitution
        corrected = HANDOFF_PREFIX_PATTERN.sub(replace_handoff_match, text)
        return corrected

    @staticmethod
    def resolve_speech_self_correction(text: str) -> str:
        """
        Handles natural speech self-corrections (e.g. 'Connect me with Forge... actually no, Aria.').
        """
        patterns = [
            r"(.*?)(?:actually no|no wait|I mean|change that to|instead of that|rather)\s+(.*)",
        ]
        for pattern in patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                first_part, corrected_part = match.groups()
                logger.info(f"[STT CORRECTOR] Speech self-correction: '{text}' -> '{corrected_part.strip()}'")
                return corrected_part.strip()
        return text

    def process_transcript(self, raw_transcript: str) -> Dict[str, Any]:
        """
        Complete normalization pipeline:
        RAW STT -> Technical Normalization -> Contextual Agent Normalization -> NORMALIZED STT
        """
        if not raw_transcript or not isinstance(raw_transcript, str):
            return {
                "raw_transcript": "",
                "normalized_transcript": "",
                "correction_applied": False
            }

        # 1. Resolve natural speech self-corrections
        self_corrected = self.resolve_speech_self_correction(raw_transcript)

        # 2. Apply deterministic technical term normalization
        tech_norm = self.normalize_technical_terms(self_corrected)

        # 3. Apply contextual agent handoff normalization
        final_norm = self.normalize_contextual_agent_names(tech_norm)

        correction_applied = (final_norm != raw_transcript)

        return {
            "raw_transcript": raw_transcript,
            "normalized_transcript": final_norm,
            "final_transcript": final_norm,
            "correction_applied": correction_applied
        }

global_stt_corrector = ContextualSTTCorrector()
