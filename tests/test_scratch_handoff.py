import sys
sys.path.insert(0, '.')
import re
from backend.app.agents.registry import global_agent_registry
global_agent_registry.load_definitions()
registry = global_agent_registry

handoff_regex = re.compile(
    r'(?:'
    r'connect\s+(?:me\s+)?(?:back\s+)?(?:to|with)|'
    r'talk\s+to|speak\s+(?:to|with)|chat\s+with|'
    r'switch\s+(?:me\s+)?(?:back\s+)?to|'
    r'transfer\s+(?:me\s+)?(?:back\s+)?to|'
    r'put\s+me\s+(?:back\s+)?through\s+to|'
    r'take\s+me\s+(?:back\s+)?to|bring\s+me\s+(?:back\s+)?to|'
    r'hand\s+me\s+over\s+to|pass\s+me\s+to|'
    r'let\s+me\s+(?:talk\s+to|speak\s+(?:to|with)|chat\s+with)|'
    r'(?:want|need|would\s+like)\s+to\s+(?:talk\s+to|speak\s+(?:to|with)|connect\s+(?:to|with)|chat\s+with)|'
    r'(?:can|could)\s+you\s+(?:connect\s+(?:me\s+)?(?:to|with)|put\s+me\s+through\s+to|switch\s+(?:me\s+)?to)|'
    r'reach\s+out\s+to'
    r')\s+([a-zA-Z0-9_]+)',
    re.IGNORECASE
)

def resolve_explicit_imperative_handoff(text: str):
    matches = handoff_regex.findall(text)
    for candidate in matches:
        candidate_clean = candidate.strip().lower()
        if candidate_clean == 'maya':
            continue
        for canonical_key, aliases in registry.AGENT_NAME_ALIASES.items():
            if candidate_clean == canonical_key or candidate_clean in aliases:
                return canonical_key
        for k, defs in registry.definitions.items():
            if k == 'maya':
                continue
            if candidate_clean == k.lower() or candidate_clean == defs.get('name', '').lower():
                return k
    return None

test_cases = [
    ('actually I think Tara would be better connect me to Tara', 'tara'),
    ('why did you recommend architect instead of Tara but now connect me to Tara', 'tara'),
    ('Why did you recommend Architect instead of Tara? Connect me to Tara.', 'tara'),
    ('I think Tara would be better, connect me to Tara.', 'tara'),
    ('Why did you choose Architect? I want to talk to Tara.', 'tara'),
    ('Actually switch me to Shield.', 'shield'),
    ('put me through to 4ge', 'forge'),
    ('I want to speak with Arya', 'aria'),
    ('Why did you recommend Tara instead of Architect?', None),
    ('Why did you choose Architect?', None),
    ('connect me to Byte', 'byte'),
    ('talk to Warren', 'warren'),
]

for text, expected in test_cases:
    res = resolve_explicit_imperative_handoff(text)
    status = 'PASS' if res == expected else f'FAIL (got {res})'
    print(f'[{status}] "{text}" -> {res} (expected {expected})')
