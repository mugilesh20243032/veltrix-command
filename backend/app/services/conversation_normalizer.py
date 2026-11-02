import re
import logging
from typing import Dict, Any, Optional, List, Tuple
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

class ConversationalIntent:
    FOLLOW_UP = "FOLLOW_UP"
    REFERENCE_PREVIOUS_RESULT = "REFERENCE_PREVIOUS_RESULT"
    FRESH_TELEMETRY = "FRESH_TELEMETRY"
    CUDA_CHECK = "CUDA_CHECK"
    CONTEXT_REFERENCE = "CONTEXT_REFERENCE"
    CLARIFICATION = "CLARIFICATION"
    CONCEPTUAL_QUESTION = "CONCEPTUAL_QUESTION"
    HANDOFF = "HANDOFF"
    RETURN_TO_MAYA = "RETURN_TO_MAYA"
    SESSION_RESTORE = "SESSION_RESTORE"
    ACKNOWLEDGEMENT = "ACKNOWLEDGEMENT"
    CONVERSATION_CLOSE = "CONVERSATION_CLOSE"

# Phonetic & Acoustic Corrections for Technical Vocabulary
# (Regex pattern, canonical replacement, description, confidence)
TECHNICAL_VOCAB_RULES = [
    # VRAM & RAM misrecognitions
    (r"\b(?:v-rom|v\s*rom|vrom)\b", "VRAM", "V-ROM misrecognition of VRAM", 0.99),
    (r"\b(?:v-zam|v\s*zam|vzam|v-zam\?|vzam\?)\b", "VRAM", "V-ZAM misrecognition of VRAM", 0.99),
    (r"\b(?:v-ram|v\s+ram|veeram|vee\s+ram|video\s+ram)\b", "VRAM", "VRAM acoustic normalization", 0.99),
    (r"\b(?:system\s+run|system\s+rom)\b", "system RAM", "system RAM misrecognition", 0.95),

    # CUDA misrecognitions
    (r"\b(?:coda\s+availability|coda\s+available)\b", "CUDA availability", "CODA availability misrecognition", 0.99),
    (r"\b(?:coda|koda|kuda)\b", "CUDA", "CODA acoustic misrecognition of CUDA", 0.95),

    # Quantization & GGUF
    (r"\b(?:g\s+g\s+u\s+f|g\s*g\s*u\s*f)\b", "GGUF", "GGUF normalization", 0.99),
    (r"\b(?:q\s*4\s*k\s*m|q4km|q\s+four\s+k\s+m)\b", "Q4_K_M", "Q4_K_M quantization normalization", 0.99),
    (r"\b(?:a\s*w\s*q|a\s+w\s+q)\b", "AWQ", "AWQ quantization normalization", 0.99),
    (r"\b(?:k\s*v\s*cache|key\s+value\s+cache)\b", "KV cache", "KV cache normalization", 0.99),

    # AI & LLM Terminology
    (r"\b(?:el\s+el\s+em|l\s+l\s+m|l\s*m\s*m)\b", "LLM", "LLM acoustic normalization", 0.99),
    (r"\b(?:lodge\s+language\s+model|large\s+language\s+models?)\b", "Large Language Model", "Large Language Model normalization", 0.95),
    (r"\b(?:faster\s+whisper)\b", "Faster-Whisper", "Faster-Whisper normalization", 0.99),
    (r"\b(?:lang\s+graph)\b", "LangGraph", "LangGraph normalization", 0.99),
]

# Agent Phonetic Name Mappings
AGENT_PHONETIC_CORRECTIONS = {
    "byte": [r"\bbite\b", r"\bbight\b", r"\bbytes\b", r"\bbites\b"],
    "aria": [r"\barya\b", r"\bariah\b", r"\bariya\b", r"\bairia\b"],
    "shield": [r"\bsheild\b", r"\bsheeld\b", r"\bsheilds\b"],
    "forge": [r"\bforj\b", r"\b4ge\b", r"\bfourge\b"],
    "tara": [r"\bterra\b", r"\btarah\b", r"\btaraa\b"],
    "warren": [r"\bworen\b", r"\bwarrant\b", r"\bvaran\b"],
    "maya": [r"\bmaia\b", r"\bmya\b", r"\bmyah\b", r"\bmayaa\b", r"\bmayana\b"],
}

# Contextual corruption: "freedom usage" / "how much freedom" -> "how much GPU resource" in Byte/GPU context
GPU_FREEDOM_PATTERN = re.compile(
    r"\b(?:how\s+much\s+)?freedom(?:\s+usage|\s+i\s+am\s+(?:i\s+)?using|\s+am\s+i\s+using)?\b",
    re.IGNORECASE
)

# Conversation close patterns
CONVERSATION_CLOSE_PATTERNS = [
    r"\b(?:that's|that\s+is)\s+(?:enough|all)(?:\s+for\s+me|\s+for\s+now)?\b",
    r"\bthis\s+(?:will\s+be|is)\s+enough(?:\s+for\s+me|\s+for\s+now)?\b",
    r"\bthat\s+will\s+be\s+enough(?:\s+for\s+me|\s+for\s+now)?\b",
    r"\benough\s+(?:for\s+now|for\s+me)\b",
    r"\bno\s+thanks?\b",
    r"\bno\s+thank\s+you\b",
    r"\b(?:i'm|i\s+am)\s+done\b",
    r"\bnever\s*mind\b",
    r"\bwe're\s+done\b",
    r"\bthat\s+will\s+be\s+all\b",
    r"\bthat\s+is\s+all\b"
]

# Historical reference query patterns (summarize previous results without fresh tool execution)
HISTORICAL_REFERENCE_PATTERNS = [
    r"\bremind\s+me(?:\s+again|\s+what\s+you\s+found)?\b",
    r"\bwhat\s+did\s+you\s+find\b",
    r"\bwhat\s+were\s+we\s+(?:checking|doing)\b",
    r"\bwhat\s+was\s+(?:the\s+temperature|my\s+vram|the\s+number|my\s+gpu\s+stats)\b",
    r"\bwhat\s+temperature\s+did\s+you\s+(?:tell|give)\s+me\b",
    r"\btell\s+me\s+that\s+again\b",
    r"\bsame\s+thing\s+again\b"
]

# Fresh telemetry query patterns (must run fresh tool)
FRESH_TELEMETRY_PATTERNS = [
    r"\b(?:now|currently|right\s+now|live|at\s+the\s+moment)\b",
    r"\bcheck\s+(?:my\s+)?(?:gpu|vram|temperature|cuda)\b",
    r"\bwhat\s+is\s+(?:my\s+)?(?:current\s+)?(?:gpu\s+)?temperature\s+now\b",
    r"\bhow\s+much\s+vram\s+(?:am\s+i|i\s+am)\s+using\s+(?:now|currently)\b",
    r"\bhow\s+hot\s+is\s+it\s+now\b"
]


class ConversationNormalizer:
    """
    Deterministic & Context-Aware Conversational Normalizer.
    Preserves raw Whisper transcript and produces structured normalized transcript,
    correction logs, and intent classification.
    """

    def normalize_transcript(
        self,
        raw_text: str,
        active_agent: Optional[str] = None,
        task_context: Optional[str] = None,
        recent_context: Optional[List[Dict[str, str]]] = None,
        agent_session: Optional[Any] = None
    ) -> Dict[str, Any]:
        """
        Context-aware transcript normalization.
        Repairs technical vocabulary, resolves phonetic agent names, and handles
        domain-specific STT corruptions (e.g. 'freedom' -> 'GPU resource' in Byte context).
        """
        if not raw_text or not isinstance(raw_text, str):
            return {
                "raw_text": "",
                "normalized_text": "",
                "interpreted_request": "",
                "corrections": [],
                "confidence": 1.0
            }

        normalized = raw_text.strip()
        corrections: List[Dict[str, Any]] = []

        active_k = (active_agent or "").strip().lower()
        task_ctx = (task_context or "").lower()
        if agent_session and hasattr(agent_session, "task_objective"):
            task_ctx += f" {agent_session.task_objective}".lower()

        # 1. Deterministic Technical Vocabulary Corrections
        for pattern, replacement, desc, conf in TECHNICAL_VOCAB_RULES:
            match = re.search(pattern, normalized, flags=re.IGNORECASE)
            if match:
                orig_segment = match.group(0)
                # Only apply CUDA correction if in Byte/GPU context or word explicitly looks like CUDA query
                if replacement == "CUDA" and orig_segment.lower() in ("coda", "koda"):
                    is_gpu_context = (active_k == "byte") or any(w in task_ctx or w in normalized.lower() for w in ["gpu", "vram", "nvidia", "hardware", "rtx", "availability", "driver"])
                    if not is_gpu_context:
                        continue

                normalized = re.sub(pattern, replacement, normalized, flags=re.IGNORECASE)
                corrections.append({
                    "original": orig_segment,
                    "replacement": replacement,
                    "reason": desc,
                    "confidence": conf
                })

        # 2. Contextual Agent Name Correction (e.g. "bite" -> "Byte" when Byte is active or addressed)
        if active_k in AGENT_PHONETIC_CORRECTIONS:
            for pat in AGENT_PHONETIC_CORRECTIONS[active_k]:
                match = re.search(pat, normalized, flags=re.IGNORECASE)
                if match:
                    orig_segment = match.group(0)
                    target_name = active_k.capitalize()
                    normalized = re.sub(pat, target_name, normalized, flags=re.IGNORECASE)
                    corrections.append({
                        "original": orig_segment,
                        "replacement": target_name,
                        "reason": f"Active specialist name normalization ({active_k})",
                        "confidence": 0.99
                    })

        # Also normalize other agent names if prefixed with handoff, addressing markers, or distinctive misspellings
        for agent_key, patterns in AGENT_PHONETIC_CORRECTIONS.items():
            if agent_key == active_k:
                continue
            for pat in patterns:
                is_distinctive = any(d in pat for d in ["sheild", "sheeld", "4ge", "forj", "fourge", "terra", "arya"])
                prefix_pat = r'(?:connect\s+(?:me\s+)?(?:to|with)|switch\s+(?:me\s+)?to|talk\s+to|speak\s+with|ask\s+|with\s+|thank\s+you\s+|thanks\s+)' + pat[2:]
                match = re.search(pat if is_distinctive else prefix_pat, normalized, flags=re.IGNORECASE)
                if match:
                    orig_segment = match.group(0)
                    target_name = agent_key.capitalize()
                    normalized = re.sub(pat, target_name, normalized, flags=re.IGNORECASE)
                    corrections.append({
                        "original": orig_segment,
                        "replacement": target_name,
                        "reason": f"Phonetic agent name correction ({agent_key})",
                        "confidence": 0.95
                    })

        # 3. Contextual STT Corruption: "freedom usage" / "how much freedom" in Byte/GPU context
        is_byte_gpu_context = (active_k == "byte") or any(w in task_ctx for w in ["gpu", "vram", "hardware", "telemetry", "rtx"])
        if is_byte_gpu_context and "freedom" in normalized.lower():
            match = GPU_FREEDOM_PATTERN.search(normalized)
            if match:
                orig_segment = match.group(0)
                # Replace with GPU resource query
                sub_replacement = "how much VRAM" if "how much" in orig_segment.lower() else "VRAM usage"
                normalized = GPU_FREEDOM_PATTERN.sub(sub_replacement, normalized)
                corrections.append({
                    "original": orig_segment,
                    "replacement": sub_replacement,
                    "reason": "Contextual STT corruption repair ('freedom' -> VRAM/GPU resource in Byte context)",
                    "confidence": 0.92
                })

        # 4. Synthesize Interpreted Request
        interpreted = normalized
        if is_byte_gpu_context:
            if "vram" in normalized.lower() and ("using" in normalized.lower() or "how much" in normalized.lower()):
                interpreted = "User is asking for current GPU VRAM usage."
            elif "temperature" in normalized.lower():
                interpreted = "User is asking for GPU temperature telemetry."
            elif "cuda" in normalized.lower():
                interpreted = "User is checking CUDA availability on local GPU."

        return {
            "raw_text": raw_text,
            "normalized_text": normalized,
            "interpreted_request": interpreted,
            "corrections": corrections,
            "confidence": min([c["confidence"] for c in corrections]) if corrections else 1.0
        }

    def classify_conversational_intent(
        self,
        text: str,
        active_agent: Optional[str] = "maya",
        task_context: Optional[str] = None,
        agent_session: Optional[Any] = None,
        session: Optional[Any] = None,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        recent_history: Optional[List[Dict[str, str]]] = None,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Classifies explicit conversational intent and determines whether fresh tool execution,
        session historical reference, conversation close, or handoff is needed.
        """
        active_session = session or agent_session
        history = recent_history or conversation_history
        p_lower = text.lower().strip()
        active_k = (active_agent or "maya").strip().lower()

        # 1. Return to Maya (Governing action if user says 'Thank you Byte, get back to Maya')
        if active_k != "maya" and any(p in p_lower for p in ["get back to maya", "go back to maya", "return to maya", "switch back to maya", "talk to maya", "get back to mayana", "go back to mayana", "return to mayana", "back to mayana"]):
            return {
                "intent": ConversationalIntent.RETURN_TO_MAYA,
                "entity": "router_maya",
                "requires_tool": False,
                "requires_fresh_data": False,
                "context_source": "specialist_debrief",
                "interpreted_request": "User wants to return control to central companion Maya."
            }

        # 2. Conversation Close & Polite Ending ("No, thank you, bite. This is enough for me.", "That's enough")
        is_close = any(re.search(pat, p_lower) for pat in CONVERSATION_CLOSE_PATTERNS)
        if is_close:
            return {
                "intent": ConversationalIntent.CONVERSATION_CLOSE,
                "entity": "conversation_close",
                "requires_tool": False,
                "requires_fresh_data": False,
                "context_source": "polite_acknowledgement",
                "interpreted_request": "User is closing or ending the current conversation.",
                "response_hint": "Provide a warm, concise closing without repeating technical data or tool execution."
            }

        # 3. Session Restore ("Go back to Byte", "Let's continue with Byte", "Connect me to Byte")
        restore_match = re.search(r'(?:go\s+back\s+to|return\s+to|switch\s+back\s+to|continue\s+with|connect\s+(?:me\s+)?(?:back\s+)?to)\s+([a-zA-Z0-9_]+)', p_lower)
        if restore_match and restore_match.group(1).lower() != "maya":
            target = restore_match.group(1).lower()
            return {
                "intent": ConversationalIntent.SESSION_RESTORE,
                "entity": target,
                "requires_tool": False,
                "requires_fresh_data": False,
                "context_source": "restored_specialist_session",
                "interpreted_request": f"User wants to resume or connect with specialist {target.capitalize()}."
            }

        # 4. Historical References & Summaries ("Remind me again", "What did you find?", "What were we checking?")
        if re.search(r'\bwhat\s+were\s+we\s+(?:checking|doing)\b', p_lower):
            return {
                "intent": ConversationalIntent.CONTEXT_REFERENCE,
                "entity": "task_objective_and_findings",
                "requires_tool": False,
                "requires_fresh_data": False,
                "context_source": "current_specialist_session",
                "interpreted_request": "User is asking what task or status we were previously checking.",
                "response_hint": "Recall the ongoing task objective and prior findings without running fresh tools."
            }

        is_historical = any(re.search(pat, p_lower) for pat in HISTORICAL_REFERENCE_PATTERNS)
        if is_historical:
            return {
                "intent": ConversationalIntent.REFERENCE_PREVIOUS_RESULT,
                "entity": "session_findings_summary",
                "requires_tool": False,
                "requires_fresh_data": False,
                "context_source": "current_specialist_session",
                "interpreted_request": "User is requesting a reminder or summary of prior session findings.",
                "response_hint": "Summarize prior session findings and task objective without running fresh tools."
            }

        # 5. Conceptual Explanation (e.g. "what is VRAM", "what is GPU", "what does CUDA mean")
        if re.search(r'^(?:what\s+is|what\s+does|explain|define|tell\s+me\s+about)\s+(?:gpu|vram|cuda|quantization)\b', p_lower) and not any(w in p_lower for w in ["my", "current", "now", "usage", "utilization", "temperature", "check"]):
            return {
                "intent": ConversationalIntent.CONCEPTUAL_QUESTION,
                "entity": "conceptual_definition",
                "requires_tool": False,
                "requires_fresh_data": False,
                "context_source": "knowledge_direct",
                "interpreted_request": f"User is asking a conceptual definition: '{text}'."
            }

        # 6. Fresh Telemetry vs Cached Findings for Hardware/Byte
        if active_k == "byte":
            has_fresh_kw = any(re.search(pat, p_lower) for pat in FRESH_TELEMETRY_PATTERNS)
            is_asking_earlier = any(w in p_lower for w in ["earlier", "previously", "before", "did you tell me", "were my", "was the"])

            if is_asking_earlier:
                return {
                    "intent": ConversationalIntent.REFERENCE_PREVIOUS_RESULT,
                    "entity": "prior_hardware_metrics",
                    "requires_tool": False,
                    "requires_fresh_data": False,
                    "context_source": "current_specialist_session",
                    "interpreted_request": "User is asking about previous GPU metrics reported earlier."
                }

            # Check if asking about temperature, vram, cuda, gpu utilization
            is_temp = "temperature" in p_lower or "hot" in p_lower
            is_vram = "vram" in p_lower or "gpu resource" in p_lower or ("memory" in p_lower and "system" not in p_lower)
            is_cuda = "cuda" in p_lower
            is_util = "utilization" in p_lower or "how busy" in p_lower or "compute" in p_lower

            has_gpu_check = any(w in p_lower for w in ["check gpu", "check my gpu", "check status", "check the gpu", "check telemetry", "check vram", "check cuda", "gpu status"])
            if is_cuda:
                return {
                    "intent": ConversationalIntent.CUDA_CHECK,
                    "entity": "cuda_availability",
                    "requires_tool": True,
                    "requires_fresh_data": True,
                    "context_source": "deterministic_hardware_check",
                    "interpreted_request": "User is checking CUDA availability on local GPU."
                }
            if is_temp or is_vram or is_util or (has_fresh_kw and ("gpu" in p_lower or "hardware" in p_lower)) or has_gpu_check:
                interpreted = "User is asking for current GPU VRAM usage." if is_vram else "User is asking for current GPU temperature." if is_temp else "User is asking for current GPU compute utilization." if is_util else "User is requesting fresh GPU diagnostics."
                return {
                    "intent": ConversationalIntent.FRESH_TELEMETRY,
                    "entity": "gpu_temperature" if is_temp else "vram_usage" if is_vram else "gpu_utilization" if is_util else "gpu_telemetry",
                    "requires_tool": True,
                    "requires_fresh_data": True,
                    "context_source": "live_hardware_tool",
                    "interpreted_request": interpreted
                }

            # Short pronoun / follow-up queries: "and temperature?", "what about CUDA?", "how hot is it?"
            if p_lower.startswith(("and ", "what about ", "how about ", "is it ", "how hot is it")):
                return {
                    "intent": "FOLLOW_UP",
                    "entity": "pronoun_followup",
                    "requires_tool": True,
                    "requires_fresh_data": True,
                    "context_source": "current_specialist_session",
                    "interpreted_request": f"User is asking a contextual follow-up query: '{text}'."
                }

        # Default standard turn
        return {
            "intent": "FOLLOW_UP" if active_k != "maya" else "STANDARD_TURN",
            "entity": "domain_query",
            "requires_tool": False,
            "requires_fresh_data": False,
            "context_source": "active_conversation",
            "interpreted_request": text
        }

    def resolve_pronoun_followup(
        self,
        text: str,
        active_agent: Optional[str] = None,
        agent_session: Optional[Any] = None,
        session: Optional[Any] = None,
        recent_history: Optional[List[Dict[str, str]]] = None,
        **kwargs
    ) -> str:
        """
        Resolves short follow-ups and pronouns like 'it', 'the number', 'and temperature?'
        against the active task objective, findings, and conversation history.
        """
        p_lower = text.lower().strip()
        active_sess = session or agent_session
        hist_text = " ".join([h.get("message", "") for h in (recent_history or [])]).lower()
        has_cuda_context = (
            (active_sess and ("cuda" in active_sess.task_objective.lower() or "cuda" in str(active_sess.latest_findings).lower()))
            or "cuda" in hist_text
        )

        # "how hot is it?" -> "what is the GPU temperature?"
        if re.search(r'\bhow\s+hot\s+is\s+it\b', p_lower):
            return "What is the GPU temperature?"

        # "is it available?" -> in CUDA context
        if re.search(r'\bis\s+it\s+available\b', p_lower):
            if has_cuda_context:
                return "Is CUDA available on my device?"
            return "Is the GPU available?"

        # "and temperature?" / "and what temperature is it now about the gpu?"
        if re.search(r'\b(?:and\s+)?temperature\b', p_lower):
            return "What is the GPU temperature?"

        # "what about CUDA?" / "what about VRAM?"
        if p_lower.startswith("what about "):
            topic = p_lower[len("what about "):].strip()
            return f"Check {topic} on my GPU."

        return text

    classify_intent = classify_conversational_intent


global_conversation_normalizer = ConversationNormalizer()
