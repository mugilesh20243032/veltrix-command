import sys
import os

sys.path.insert(0, os.path.abspath("."))

from backend.app.services.llm_provider import global_llm_provider

prompt = "what are the latest nvidia gpu releases?"
system_prompt = "You are Aria, AI Research Specialist in the AI / Technology Department."

res = global_llm_provider._fallback_completion(prompt, system_prompt)
print("Fallback completion output for Test D:")
print(res)
