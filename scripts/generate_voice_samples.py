"""Write one intro clip per agent, spoken in that agent's own Kokoro voice.

Run inside the backend container (needs CUDA or a patient CPU):
    docker exec ai_org_backend python scripts/generate_voice_samples.py
Clips land in /workspace/voice_samples (host: ./workspace/voice_samples).
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app.agents.registry import global_agent_registry
from backend.app.voice.kokoro_engine import global_kokoro_engine
from backend.app.voice.voice_roster import AGENT_VOICES

OUT = os.getenv("VOICE_SAMPLES_DIR", "/workspace/voice_samples")


def main() -> None:
    global_agent_registry.load_definitions()
    os.makedirs(OUT, exist_ok=True)
    for agent, voice in AGENT_VOICES.items():
        d = global_agent_registry.definitions.get(agent, {})
        name, role = d.get("name", agent.capitalize()), d.get("role", "specialist")
        text = f"Hi, I'm {name}. I'm your {role}. How can I help you today?"
        wav = global_kokoro_engine.synthesize(text, voice.voice, voice.speed)
        path = os.path.join(OUT, f"{agent}_{name}_{voice.gender}_{voice.voice.replace(',', '+')}.wav")
        with open(path, "wb") as f:
            f.write(wav)
        print(f"{agent:11} {name:11} {voice.gender:6} {voice.voice:20} -> {os.path.basename(path)}")
    print(f"\n{len(AGENT_VOICES)} clips written to {OUT} (device: {global_kokoro_engine.device})")


if __name__ == "__main__":
    main()
