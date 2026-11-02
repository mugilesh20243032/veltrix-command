import sys
import os

sys.path.insert(0, os.path.abspath("."))

from backend.app.services.llm_provider import global_llm_provider

telemetry = global_llm_provider.get_telemetry()
print("Telemetry Output:")
print(telemetry)
