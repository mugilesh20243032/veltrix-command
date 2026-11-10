"""Shared helpers for the Phase B tool tests."""
import json

from backend.app.tools.impl import _common


class FakeLLM:
    """Stands in for the language model. Returns scripted replies; the last one repeats."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.fallback_count = 0
        self.calls = []

    async def generate(self, prompt, system="", temperature=0.3, max_tokens=1024, timeout=None):
        self.calls.append({"prompt": prompt, "system": system, "timeout": timeout})
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


class DownLLM(FakeLLM):
    """A model that is offline: the real provider serves canned text and counts a fallback."""

    async def generate(self, prompt, system="", temperature=0.3, max_tokens=1024, timeout=None):
        self.calls.append({"prompt": prompt, "system": system, "timeout": timeout})
        self.fallback_count += 1
        return "Hello! I am your assistant. How can I help?"


def use_llm(monkeypatch, llm):
    monkeypatch.setattr(_common, "get_llm", lambda: llm)
    return llm


def js(**kw):
    return json.dumps(kw)


async def run(executor, tool, query, agent="maya"):
    """Run one tool through the executor, like the pipeline does, and return its result."""
    return (await executor.execute_agent_tools(agent, [tool], query))[tool]
