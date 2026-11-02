import re
from backend.app.agents.registry import global_agent_registry
global_agent_registry.load_definitions()

p_lower = "okay i'll is connected scout then so i can actually discuss with him for the"

casual_patterns = [
    "how are you", "how's it going", "good morning", "good evening", "hello", "hi", "hey",
    "what are you doing", "what is your status", "your current status", "assigned tasks",
    "what can you do", "who are you", "tell me about yourself", "how do you work", "thank you", "thanks"
]

for p in casual_patterns:
    if p in p_lower:
        print("MATCHED CASUAL PATTERN:", p)

for k, d in global_agent_registry.definitions.items():
    if k == "maya":
        continue
    agent_name = d.get("name", k).lower()
    pattern = r'\b(' + re.escape(k) + r'|' + re.escape(agent_name) + r'|' + re.escape(k) + r's)\b'
    if re.search(pattern, p_lower):
        print(f"MATCHED AGENT KEY: {k}")
        has_trigger = any(w in p_lower for w in ["connect", "connected", "talk", "speak", "discuss", "switch", "get connected", "chat"])
        print(f"HAS TRIGGER: {has_trigger}")
