import re
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

# Agent Voice Prosody / Personality Profiles
AGENT_VOICE_PROFILES = {
    "maya": {"pitch": "1.0", "rate": "1.0", "tone": "warm, conversational, attentive"},
    "warren": {"pitch": "0.95", "rate": "1.05", "tone": "confident, articulate, professional"},
    "aria": {"pitch": "1.0", "rate": "0.98", "tone": "thoughtful, precise, analytical"},
    "dev": {"pitch": "0.92", "rate": "1.0", "tone": "calm, clear, direct"},
    "tara": {"pitch": "1.05", "rate": "1.02", "tone": "enthusiastic, creative, vivid"},
    "shield": {"pitch": "0.90", "rate": "0.95", "tone": "firm, authoritative, deliberate"},
}

class ConversationalVoiceFormatter:
    """
    Reformats raw agent LLM outputs into natural, human-like conversational turns.
    Enforces a balanced response length (2 to 4 sentences), strips visual markdown
    formatting for TTS speech engines, and strips robotic AI cliches.
    """

    @staticmethod
    def strip_visual_markdown(text: str) -> str:
        """Strips visual markdown artifacts so text reads cleanly in TTS engines."""
        if not text:
            return ""

        # Remove code blocks
        text = re.sub(r'```[\s\S]*?```', '', text)
        # Remove inline code backticks
        text = re.sub(r'`([^`]+)`', r'\1', text)
        # Remove bold/italic asterisks & underscores
        text = re.sub(r'\*{1,3}([^*]+)\*{1,3}', r'\1', text)
        text = re.sub(r'_{1,3}([^_]+)_{1,3}', r'\1', text)
        # Remove headers
        text = re.sub(r'^[#]+\s*', '', text, flags=re.MULTILINE)
        # Convert bullet points / numbered lists into natural speech flow
        text = re.sub(r'^\s*[-*•]\s*', ', ', text, flags=re.MULTILINE)
        text = re.sub(r'^\s*\d+\.\s*', ', ', text, flags=re.MULTILINE)
        # Remove URLs
        text = re.sub(r'https?://\S+', '', text)
        # Remove excess whitespace and newlines
        text = re.sub(r'\s+', ' ', text).strip()
        # Clean double commas
        text = re.sub(r',\s*,', ',', text)
        
        return text

    @staticmethod
    def strip_robotic_cliches(text: str) -> str:
        """Strips robotic AI intro/outro boilerplate and verbose preamble."""
        cliches = [
            r"As an AI (language model|assistant|specialist),?\s*",
            r"I am a (highly advanced )?language model (designed to assist and provide value to users like you|created by [^.,]+)[.,]?\s*",
            r"I am programmed to\s*",
            r"Here is the information you requested:?\s*",
            r"Let me assist you with that\.?\s*",
            r"Hope this helps!?\s*$"
        ]
        for pattern in cliches:
            text = re.sub(pattern, "", text, flags=re.IGNORECASE).strip()
        return text

    @classmethod
    def clean_dangling_phrases(cls, text: str) -> str:
        """Cleans up trailing colons, dangling list intro words, and punctuation artifacts."""
        text = text.strip()
        # Dangling intro markers at the end of a sentence (require word boundaries)
        dangling_patterns = [
            r",?\s*\b(including|such as|for example|like|specifically|namely|functions like|tasks like|following|with)\b[:\s.]*$",
            r",?\s*\b(and|or|to|for|with|in|at|by)\b[:\s.]*$",
            r":\s*\.?$",
            r":\s*$"
        ]
        for pat in dangling_patterns:
            text = re.sub(pat, "", text, flags=re.IGNORECASE).strip()
        
        # Replace trailing punctuation artifacts like ':.' or '..'
        text = re.sub(r'[:;,]\s*\.', '.', text)
        text = re.sub(r'\.{2,}', '.', text)

        if text and not text.endswith(('.', '!', '?')):
            text += "."

        return text

    @classmethod
    def format_human_conversational_turn(cls, text: str, agent_key: str = "maya", min_sentences: int = 1, max_sentences: int = 4) -> Dict[str, Any]:
        """
        Processes raw agent text into a concise, human-like conversational turn.
        Shortens long speech, strips robotic preamble, preserves complete thoughts, and merges short salutations.
        """
        cleaned = cls.strip_visual_markdown(text)
        cleaned = cls.strip_robotic_cliches(cleaned)

        if not cleaned:
            cleaned = "I'm here and ready to help. What are you working on today?"

        # Split into complete sentences using punctuation boundaries
        raw_sentences = re.split(r'(?<=[.!?])\s+', cleaned)
        sentences = [s.strip() for s in raw_sentences if s.strip() and len(s.strip()) > 3]

        # If the first sentence is a short greeting like "Hello!" or "Hi there!", merge it with the subsequent sentence
        if len(sentences) > 1 and len(sentences[0].split()) <= 3 and len(sentences[0]) <= 15:
            sentences = [f"{sentences[0]} {sentences[1]}"] + sentences[2:]

        if not sentences:
            sentences = [cleaned]

        # Enforce concise conversational balance (up to max_sentences)
        if len(sentences) > max_sentences:
            sentences = sentences[:max_sentences]
        
        conversational_text = " ".join(sentences)
        conversational_text = cls.clean_dangling_phrases(conversational_text)

        voice_profile = AGENT_VOICE_PROFILES.get(agent_key.lower(), AGENT_VOICE_PROFILES["maya"])

        return {
            "conversational_text": conversational_text,
            "tts_clean_voiceline": conversational_text,
            "sentence_count": len(sentences),
            "voice_profile": voice_profile
        }

global_conversational_formatter = ConversationalVoiceFormatter()
