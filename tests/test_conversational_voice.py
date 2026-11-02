import pytest
from backend.app.voice.conversational_formatter import global_conversational_formatter

def test_strip_visual_markdown():
    raw_markdown = "**Important Announcement**: Here is the code snippet:\n```python\nprint('hello')\n```\n- Point 1: `fastapi` is ready.\n- Point 2: Check https://example.com"
    cleaned = global_conversational_formatter.strip_visual_markdown(raw_markdown)
    assert "**" not in cleaned
    assert "```" not in cleaned
    assert "https://" not in cleaned
    assert "Point 1:" in cleaned

def test_human_conversational_turn_formatting():
    long_raw_text = (
        "**Hello!** As an AI assistant, I can help you with that. "
        "First, we deployed the new vLLM inference engine on our NVIDIA GPUs today. "
        "In addition, the Qdrant vector database has been synchronized across all nodes. "
        "Finally, our benchmarks show a 40% reduction in end-to-end latency. "
        "Here is more extra text that should be trimmed to maintain human-like conversation length."
    )
    result = global_conversational_formatter.format_human_conversational_turn(long_raw_text, agent_key="warren", min_sentences=2, max_sentences=4)
    
    assert "conversational_text" in result
    assert "tts_clean_voiceline" in result
    assert result["sentence_count"] <= 4
    assert result["sentence_count"] >= 2
    assert "As an AI assistant" not in result["conversational_text"]
    assert result["voice_profile"]["tone"] is not None
