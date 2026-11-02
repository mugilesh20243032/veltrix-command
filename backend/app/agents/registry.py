import os
import glob
import yaml
import logging
from typing import Dict, List, Optional, Any, Tuple
from sqlmodel import Session, select
from backend.app.config import settings
from backend.app.models.entities import Agent

logger = logging.getLogger(__name__)

class AgentRegistry:
    """
    Registry for loading declarative YAML agent definitions, syncing them to the database,
    and retrieving agents by key, department, role, or keywords.
    """
    def __init__(self, definitions_dir: str = None):
        self.definitions_dir = definitions_dir or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "agent-definitions")
        self.definitions: Dict[str, Dict[str, Any]] = {}
        self.load_definitions()

    def load_definitions(self) -> Dict[str, Dict[str, Any]]:
        """Parses all .yaml agent files in agent-definitions/."""
        if not os.path.exists(self.definitions_dir):
            os.makedirs(self.definitions_dir, exist_ok=True)
            
        pattern = os.path.join(self.definitions_dir, "*.yaml")
        yaml_files = glob.glob(pattern)
        
        loaded = {}
        for filepath in yaml_files:
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f)
                    if data and "id" in data:
                        agent_key = data["id"].lower()
                        loaded[agent_key] = data
            except Exception as e:
                logger.error(f"Error loading agent definition file {filepath}: {e}")
                
        self.definitions = loaded
        logger.info(f"Loaded {len(loaded)} declarative agent definitions from {self.definitions_dir}")
        return self.definitions

    def sync_to_db(self, session: Session):
        """Syncs all loaded definitions into PostgreSQL database."""
        if not self.definitions:
            self.load_definitions()
            
        for key, data in self.definitions.items():
            existing = session.exec(select(Agent).where(Agent.agent_key == key)).first()
            if existing:
                existing.name = data.get("name", existing.name)
                existing.role = data.get("role", existing.role)
                existing.department = data.get("department", existing.department)
                existing.personality = data.get("personality", existing.personality)
                existing.system_prompt = data.get("system_prompt", existing.system_prompt)
                existing.capabilities = data.get("capabilities", existing.capabilities)
                existing.tools = data.get("tools", existing.tools)
                existing.autonomy_level = data.get("autonomy_level", existing.autonomy_level)
                session.add(existing)
            else:
                agent = Agent(
                    agent_key=key,
                    name=data.get("name", key.capitalize()),
                    role=data.get("role", "Specialist"),
                    department=data.get("department", "General"),
                    personality=data.get("personality", "Helpful companion"),
                    system_prompt=data.get("system_prompt", "You are an AI companion."),
                    capabilities=data.get("capabilities", []),
                    tools=data.get("tools", []),
                    autonomy_level=data.get("autonomy_level", 1),
                    status="IDLE",
                    health="HEALTHY"
                )
                session.add(agent)
        session.commit()

    def get_agent_definition(self, agent_key: str) -> Optional[Dict[str, Any]]:
        if not self.definitions:
            self.load_definitions()
        return self.definitions.get(agent_key.lower())

    # Agents whose id / name is also an ordinary English word. Mentioning one of these inside a
    # sentence ("tell me a story", "open the report") must NOT route to the agent. They only match
    # when the whole utterance is the bare name ("Story", "hey Pulse"). An explicit handoff phrase
    # ("connect me to open") is resolved separately and still works.
    COMMON_WORD_AGENT_KEYS = frozenset({
        "open", "echo", "story", "writer", "pulse", "library", "lens", "muse", "sage", "scholar",
        "scout", "mentor", "orbit", "forge", "dev", "testy", "ledger", "connector", "historian",
        "strategist", "skeptic", "architect", "shield", "robo", "pixel", "sonic", "atlas", "phoenix",
    })
    _ADDRESS_FILLERS = frozenset({"hey", "hi", "hello", "ok", "okay", "yo", "please"})

    @classmethod
    def _is_bare_address(cls, text: str, *names: str) -> bool:
        """True when the utterance is just one of `names`, optionally prefixed by a greeting."""
        import re
        tokens = [t for t in re.findall(r"[a-z0-9']+", text.lower()) if t not in cls._ADDRESS_FILLERS]
        return len(tokens) == 1 and tokens[0] in {n.lower() for n in names}

    # Dynamic Phonetic STT Aliases for Agent Names
    AGENT_NAME_ALIASES = {
        "byte": ["byte", "bite", "bytes", "bites"],
        "aria": ["aria", "arya", "arias", "aryas"],
        "forge": ["forge", "forj", "forged", "4ge"],
        "tara": ["tara", "tarah", "taraa"],
        "warren": ["warren", "woren", "warrant"],
        "shield": ["shield", "sheild", "shields", "sheilds"],
        "arjun": ["arjun", "arjoon"],
        "pulse": ["pulse", "puls"],
        "architect": ["architect", "artitect"]
    }

    def normalize_agent_names_in_text(self, text: str) -> Tuple[str, Optional[str]]:
        """
        Scans text for phonetic STT agent name aliases and normalizes them to standard canonical agent keys.
        Returns (normalized_text, matched_agent_key).
        """
        if not text:
            return "", None

        text_lower = text.lower()
        import re

        matched_key = None
        normalized_text = text

        for canonical_key, aliases in self.AGENT_NAME_ALIASES.items():
            if canonical_key in self.COMMON_WORD_AGENT_KEYS and not self._is_bare_address(text, *aliases):
                continue
            for alias in aliases:
                pattern = r'\b' + re.escape(alias) + r'\b'
                if re.search(pattern, text_lower, flags=re.IGNORECASE):
                    matched_key = canonical_key
                    canonical_name = (self.definitions.get(canonical_key, {}).get("name") or canonical_key.capitalize())
                    normalized_text = re.sub(pattern, canonical_name, normalized_text, flags=re.IGNORECASE)
                    break
            if matched_key:
                break

        return normalized_text, matched_key

    def find_agent_by_name_or_alias(self, text: str) -> Optional[str]:
        """Scans text for explicit agent name or phonetic alias matches (excluding general routing keywords)."""
        if not text:
            return None

        # 1. Phonetic STT Aliases
        norm_text, key = self.normalize_agent_names_in_text(text)
        if key:
            return key

        text_lower = text.lower()
        import re

        # 2. Direct Whole-Word Agent Name or ID match
        for k, defs in self.definitions.items():
            if k == "maya":
                continue
            name = defs.get("name", k).lower()
            if k in self.COMMON_WORD_AGENT_KEYS and not self._is_bare_address(text, k, name, k + "s"):
                continue
            pattern = r'\b(' + re.escape(k) + r'|' + re.escape(name) + r'|' + re.escape(k) + r's)\b'
            if re.search(pattern, text_lower):
                return k
        return None

    def find_agent_by_routing_keyword(self, text: str) -> Optional[str]:
        if not text:
            return None

        # 0. Check Explicit Name or Phonetic STT Aliases
        explicit_match = self.find_agent_by_name_or_alias(text)
        if explicit_match:
            return explicit_match

        normalized_text, _ = self.normalize_agent_names_in_text(text)
        text_lower = normalized_text.lower()
        import re

        # 1. Direct Whole-Word Name / Key Matching (e.g. "scout", "scouts", "warren", "dev")
        for key, defs in self.definitions.items():
            if key == "maya":
                continue
            name = defs.get("name", key).lower()
            pattern = r'\b(' + re.escape(key) + r'|' + re.escape(name) + r'|' + re.escape(key) + r's)\b'
            if re.search(pattern, text_lower):
                if key == "connector" and not any(phrase in text_lower for phrase in ["connector agent", "cross-agent", "cross agent", "connector specialist"]):
                    continue
                return key

        # 2. Routing Keywords Matching (Whole Word)
        for key, defs in self.definitions.items():
            if key == "maya":
                continue
            keywords = defs.get("routing_keywords", [])
            for kw in keywords:
                kw_clean = kw.strip().lower()
                if kw_clean and len(kw_clean) > 2:
                    pattern = r'\b' + re.escape(kw_clean) + r'\b'
                    if re.search(pattern, text_lower):
                        return key
        return None

    def get_organization_roster_prompt(self) -> str:
        """Generates a complete organizational roster of all 37 specialized subagents for Maya."""
        if not self.definitions:
            self.load_definitions()

        roster_lines = ["\nORGANIZATION AGENT ROSTER (37 Companions under Maya's Supervision):"]
        for key, d in sorted(self.definitions.items()):
            if key == "maya":
                continue
            name = d.get("name", key.capitalize())
            role = d.get("role", "")
            dept = d.get("department", "")
            caps = ", ".join(d.get("capabilities", []))
            tools = ", ".join(d.get("tools", []))
            roster_lines.append(f"- {name} ({key}) | Department: {dept} | Role: {role} | Capabilities: [{caps}] | Tools: [{tools}]")

        return "\n".join(roster_lines)

global_agent_registry = AgentRegistry()
