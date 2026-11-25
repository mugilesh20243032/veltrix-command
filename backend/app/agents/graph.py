import logging
import json
import re
from typing import TypedDict, List, Dict, Any, Optional
from langgraph.graph import StateGraph, END

from backend.app.services.llm_provider import global_llm_provider
from backend.app.agents.registry import global_agent_registry
from backend.app.agents.runtime import AgentRuntime
from backend.app.events import run_events

logger = logging.getLogger(__name__)

# "create a task to ...", "add a new task ...", "queue a task", "remind me to ..." : a request for Maya to record a task.
TASK_REQUEST = re.compile(r"\b(?:create|add|make|queue|schedule|set\s*up|open|log|file)\s+(?:a\s+|an\s+|the\s+|new\s+|another\s+)*(?:new\s+)?(?:task|to-?do|ticket)\b|\bnew\s+task\b|\bremind\s+me\s+to\b", re.I)

def enforce_max_sentences(text: str, max_sentences: int = 4) -> str:
    """Enforces strict sentence boundary limits (<= 4 sentences) for human-like spoken responses while preserving emotion tags."""
    if not text:
        return ""
    emotion_prefix = ""
    em_m = re.match(r'^(\[emotion:\s*[^\]]+\]\s*)', text, re.IGNORECASE)
    if em_m:
        emotion_prefix = em_m.group(1)
        text = text[len(emotion_prefix):].strip()

    cleaned = re.sub(r'\*\*(.*?)\*\*', r'\1', text)
    cleaned = re.sub(r'Tool Execution Outputs:[\s\S]*', '', cleaned)
    cleaned = re.sub(r'\{[\s\S]*"status"[\s\S]*\}', '', cleaned)
    cleaned = re.sub(r'"[a-z_]+"\s*:\s*\{[\s\S]*\}', '', cleaned)
    cleaned = re.sub(r'(Memory Retrieval Output|Task Dispatcher Output|System Health Audit Output):?', '', cleaned)
    cleaned = re.sub(r'^[#*`_-]+\s*', '', cleaned, flags=re.MULTILINE)

    # Split by sentence enders AND newlines
    raw_splits = re.split(r'(?<=[.!?])\s+|\n+', cleaned)
    valid = [s.strip() for s in raw_splits if s.strip() and len(s.strip()) > 3]

    if len(valid) > max_sentences:
        sentences_subset = valid[:max_sentences]
        result = " ".join(sentences_subset)
        if not result.endswith(('.', '!', '?')):
            result += "."
        return f"{emotion_prefix}{result}"
    elif valid:
        result = " ".join(valid)
        if not result.endswith(('.', '!', '?')):
            result += "."
        return f"{emotion_prefix}{result}"
    return f"{emotion_prefix}{cleaned[:300]}"

class AgenticState(TypedDict):
    session_id: str
    user_input: str
    current_agent: str
    target_agent: str
    intent: str  # AGENT_IDENTITY, MAYA_DIRECT, SPECIALIST_RECOMMENDATION, EXPLICIT_HANDOFF, RETURN_TO_MAYA, SUBAGENT_EXECUTION, AGENT_UNAVAILABLE, RESTORE_SPECIALIST
    sub_intent: Optional[str]
    selected_tools: List[str]
    tool_execution_plan: Optional[str]
    maya_intro: Optional[str]
    agent_response: str
    emotion: Optional[str]
    tool_outputs: Dict[str, Any]
    maya_silent_audit: Optional[str]
    recommended_agents: List[Dict[str, Any]]
    conversation_history: Optional[List[Dict[str, str]]]
    inherited_task: Optional[str]
    maya_interpretation: Optional[Dict[str, Any]]
    is_handoff_intro: Optional[bool]
    is_session_restored: Optional[bool]
    clarification_answer: Optional[str]
    pending_handoff_id: Optional[str]
    maya_debrief: Optional[Dict[str, Any]]
    agent_thinking: Optional[str]
    raw_user_input: Optional[str]
    normalized_user_input: Optional[str]
    interpreted_request: Optional[str]
    conversational_intent_data: Optional[Dict[str, Any]]

# --- LangGraph Helper Functions & Nodes ---

def strip_conversational_wrappers(text: str) -> str:
    """Strips conversational greetings and polite prefixes (e.g. 'Hi Maya, can you check...') to isolate underlying task intent."""
    cleaned = text.strip()
    pattern = r'^(?:hi|hello|hey|good\s+morning|good\s+evening|good\s+afternoon|dear)?\s*(?:maya)?\s*[,!:]?\s*(?:can\s+you|could\s+you|would\s+you|please|i\s+want\s+you\s+to|i\s+need\s+you\s+to|tell\s+me|show\s+me|check\s+for\s+me|check)?\s*'
    stripped = re.sub(pattern, '', cleaned, flags=re.IGNORECASE).strip()
    return stripped if stripped else cleaned

def is_direct_maya_address(p_lower: str, matched_agent: Optional[str] = None) -> bool:
    """
    Determines if user is directly addressing Maya or requesting return to Maya,
    distinguishing direct commands from third-person inquiries ABOUT Maya.
    """
    if not ("maya" in p_lower or matched_agent == "maya"):
        return False

    # 1. 3rd-person inquiries ABOUT Maya (e.g. "What is Maya's role?", "Tell me about Maya", "How does Maya route?")
    about_maya_patterns = [
        r'\bwhat\s+is\s+maya\b',
        r'\bwhat\s+does\s+maya\b',
        r'\bwho\s+is\s+maya\b',
        r'\btell\s+me\s+about\s+maya\b',
        r'\bhow\s+does\s+maya\b',
        r'\bhow\s+maya\s+works?\b',
        r'\bwhy\s+did\s+maya\b',
        r'\bexplain\s+maya\b',
        r'\bcan\s+maya\s+(route|connect|help|do)\b',
        r'\bdoes\s+maya\b',
        r'\bmaya\'s\b',
        r'\bmaya\s+role\b'
    ]
    if any(re.search(pat, p_lower) for pat in about_maya_patterns):
        return False

    # 2. Return / Switch / Connect verbs mentioning Maya
    return_verbs = [
        "back to maya", "back with maya", "get back to maya", "get back with maya",
        "go back to maya", "return to maya", "switch back to maya", "switch to maya",
        "take me back to maya", "bring me back to maya", "bring back maya", "i want maya",
        "let me talk to maya", "talk to maya", "speak to maya", "speak with maya",
        "connect me back to maya", "connect with maya", "connect to maya", "put me back with maya",
        "put me back to maya", "can i talk to maya", "can i speak with maya", "i want to talk to maya",
        "i need to talk to maya", "i need to speak with maya", "maya come back", "return to main",
        "disconnect", "bye maya", "maya again"
    ]
    if any(rv in p_lower for rv in return_verbs):
        return True

    # 3. Direct greetings addressing Maya (e.g. "hi maya", "hello maya", "hey maya", "hi maya how are you")
    greeting_patterns = [
        r'^(hi|hello|hey|howdy|good\s+morning|good\s+evening|good\s+afternoon|dear)\s+maya\b',
        r'\bmaya\b.*(how\s+are\s+you|how\s+are\s+you\s+doing|hows\s+it\s+going|are\s+you\s+there)',
        r'(how\s+are\s+you|how\s+are\s+you\s+doing|hows\s+it\s+going|are\s+you\s+there).*\bmaya\b',
        r'^(hi|hello|hey)\s+there\s+maya\b',
        r'^(hi|hello|hey|welcome)\s+maya\b'
    ]
    if any(re.search(gp, p_lower) for gp in greeting_patterns):
        return True

    # 4. Vocative Maya commanding or addressing (e.g. "Maya, I need your help", "Maya, what can you do", "Maya help me")
    vocative_patterns = [
        r'^maya[,!\s]+(i\s+need|i\s+want|can\s+you|could\s+you|please|help|what\s+can|how\s+can|are\s+you|listen|come\s+back)\b',
        r'\bhelp\s+me[,!\s]+maya\b',
        r'\bthank\s+you[,!\s]+maya\b',
        r'\bthanks[,!\s]+maya\b'
    ]
    if any(re.search(vp, p_lower) for vp in vocative_patterns):
        return True

    # 5. Short prompt containing "maya" and length <= 3 words (e.g. "maya", "back maya", "with maya")
    if len(p_lower.split()) <= 3 and any(w in p_lower for w in ["back", "return", "switch", "talk", "speak", "connect", "disconnect", "bye", "hi", "hello", "hey", "with"]):
        return True

    return False

def resolve_explicit_imperative_handoff(text: str, p_lower: str, registry) -> Optional[str]:
    """
    Detects if the text contains an authoritative explicit imperative handoff to a specific specialist.
    Works for both pure handoff requests and mixed-intent messages (e.g., challenges + imperative handoffs).
    Returns canonical agent key if an imperative handoff is found, else None.
    """
    if not text:
        return None

    handoff_regex = re.compile(
        r'(?:'
        r'connect\s+(?:me\s+)?(?:back\s+)?(?:to|with)|'
        r'talk\s+to|speak\s+(?:to|with)|chat\s+with|'
        r'go\s+(?:back\s+)?to|return\s+(?:back\s+)?to|'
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

    matches = handoff_regex.findall(p_lower)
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

async def intent_classifier_node(state: AgenticState) -> AgenticState:
    """Intelligent Intent Classifier: Distinguishes Maya direct talk vs specialist recommendation vs explicit handoffs vs agent switching vs routing challenges."""
    user_input = state["user_input"].strip()
    current_agent = state.get("current_agent", "maya").lower()
    history = state.get("conversation_history") or []

    registry = global_agent_registry
    if not registry.definitions:
        registry.load_definitions()

    session_id = state.get("session_id", "default_session")
    from backend.app.sessions import global_session_manager, AgentSessionStatus
    active_sess = global_session_manager.get_active_or_paused_specialist_session(session_id, current_agent)

    # Step 0: Context-Aware STT & Technical Normalization
    if state.get("normalized_user_input") and state.get("user_input") != state.get("normalized_user_input"):
        # Caller provided a new user_input for a subsequent turn
        raw_user_input = user_input
    else:
        raw_user_input = state.get("raw_user_input") or user_input
    state["raw_user_input"] = raw_user_input

    from backend.app.services.conversation_normalizer import global_conversation_normalizer
    task_ctx = state.get("inherited_task") or (active_sess.task_objective if active_sess else None)
    norm_result = global_conversation_normalizer.normalize_transcript(
        raw_text=raw_user_input,
        active_agent=current_agent,
        task_context=task_ctx,
        recent_context=history
    )
    norm_input = norm_result["normalized_text"]
    state["normalized_user_input"] = norm_input
    state["user_input"] = norm_input

    # Step A: Normalize agent names & STT variants in user_input
    norm_input, matched_agent_from_norm = registry.normalize_agent_names_in_text(norm_input)
    p_lower = norm_input.lower()

    # Step A.1: Conversational Intent Classification
    intent_meta = global_conversation_normalizer.classify_conversational_intent(
        text=norm_input,
        active_agent=current_agent,
        session=active_sess,
        recent_history=history
    )
    state["conversational_intent_data"] = intent_meta
    state["interpreted_request"] = intent_meta.get("interpreted_request")

    # Step A.2: Pronoun & Follow-up Resolution
    resolved_input = global_conversation_normalizer.resolve_pronoun_followup(
        text=norm_input,
        active_agent=current_agent,
        session=active_sess,
        recent_history=history
    )
    if resolved_input != norm_input:
        norm_input = resolved_input
        state["user_input"] = norm_input
        state["normalized_user_input"] = norm_input
        p_lower = norm_input.lower()

    # Record trajectory events for normalization and intent classification if specialist session exists
    if active_sess:
        global_session_manager.record_trajectory_event(
            session_id=session_id,
            agent_key=current_agent,
            event_type="TRANSCRIPT_NORMALIZED",
            action="normalize_transcript",
            observation={"corrections": norm_result.get("corrections", [])},
            raw_input=raw_user_input,
            normalized_input=norm_input
        )
        global_session_manager.record_trajectory_event(
            session_id=session_id,
            agent_key=current_agent,
            event_type="INTENT_CLASSIFIED",
            action="classify_intent",
            observation=intent_meta,
            raw_input=raw_user_input,
            normalized_input=norm_input
        )

    # Step A.3: Conversational Close Interception (Graceful closure without technical telemetry repetition)
    if current_agent != "maya" and intent_meta.get("intent") == "CONVERSATION_CLOSE":
        target_def = registry.get_agent_definition(current_agent) or {}
        agent_name = target_def.get("name", current_agent.capitalize())
        logger.info(f"🛑 [CONVERSATION CLOSE] User gracefully ended session with {agent_name}: '{raw_user_input}'")
        state["intent"] = "CONVERSATION_CLOSE"
        state["target_agent"] = current_agent
        state["selected_tools"] = []
        state["agent_response"] = f"You're welcome! {agent_name} is here if you need anything else."
        if active_sess:
            global_session_manager.record_trajectory_event(
                session_id=session_id,
                agent_key=current_agent,
                event_type="CONVERSATION_CLOSED",
                action="conversation_close",
                observation={"message": "Conversation closed cleanly without repeated telemetry."},
                raw_input=raw_user_input,
                normalized_input=norm_input
            )
        return state

    # Step A.4: "Who are you / what do you do" put to a specialist is answered from its definition, not by the model.
    if current_agent != "maya":
        from backend.app.agents.identity import identity_reply, is_identity_question, out_of_role_reply
        # "Who are you" and "do something I have no tool for" both have a factual answer in the definitions and tool registry, so
        # they are answered from there rather than left to a small model that will happily promise to do it.
        reply = identity_reply(current_agent) if is_identity_question(user_input) else out_of_role_reply(current_agent, user_input)
        if reply:
            logger.info(f"[IDENTITY] '{current_agent}' answered from its definition without the model.")
            state["intent"] = "AGENT_IDENTITY"
            state["target_agent"] = current_agent
            state["selected_tools"] = []
            state["agent_response"] = reply
            return state

    # Step A.5: Creating a task is Maya's own job, whatever the task is about. "Create a task to check GPU temperature" used to be taken for a
    # GPU hardware request further down and answered with a health audit instead of creating the task.
    if current_agent == "maya" and TASK_REQUEST.search(user_input):
        state["intent"] = "MAYA_DIRECT"
        state["target_agent"] = "maya"
        state["current_agent"] = "maya"
        state["recommended_agents"] = []
        return state

    # Step B.0: Affirmative Confirmation of Pending Specialist Handoff ("Yeah", "Yes", "Sure", "Go ahead", "OK")
    pending = global_session_manager.get_pending_handoff(session_id)
    affirmative_patterns = [
        r"^(?:yeah|yes|yep|sure|ok|okay|sounds\s+good|please\s+do|go\s+ahead|connect(?:\s+me)?)[.!]?$"
    ]
    if pending and any(re.search(pat, p_lower.strip()) for pat in affirmative_patterns):
        logger.info(f"🎯 [PENDING HANDOFF AFFIRMED] User confirmed with '{norm_input}' for '{pending.target_agent}'")
        sess = global_session_manager.accept_pending_handoff(pending.handoff_id)
        state["intent"] = "EXPLICIT_HANDOFF"
        state["target_agent"] = pending.target_agent
        state["current_agent"] = pending.target_agent
        state["inherited_task"] = sess.original_request
        state["maya_interpretation"] = sess.maya_interpretation
        state["is_handoff_intro"] = True
        state["recommended_agents"] = []
        return state

    # Step B: Authoritative Explicit Imperative Specialist Handoff Check
    # If the user gives a direct imperative command to connect/talk/switch to a specialist
    # (e.g. "connect me to Tara", "connect me to Byte", "actually switch me to Shield"),
    # this authoritative handoff WINS even if mixed with challenge/reconsideration language.
    imperative_handoff_agent = resolve_explicit_imperative_handoff(norm_input, p_lower, registry)
    if imperative_handoff_agent and imperative_handoff_agent != "maya":
        # 1. Check if there is an active pending handoff to this specialist
        pending = global_session_manager.get_pending_handoff(session_id)
        if pending and pending.target_agent == imperative_handoff_agent:
            logger.info(f"🎯 [PENDING HANDOFF ACCEPTED] User accepted handoff to '{imperative_handoff_agent}' for task: '{pending.original_user_request}'")
            sess = global_session_manager.accept_pending_handoff(pending.handoff_id)
            state["intent"] = "EXPLICIT_HANDOFF"
            state["target_agent"] = imperative_handoff_agent
            state["current_agent"] = imperative_handoff_agent
            state["inherited_task"] = sess.original_request
            state["maya_interpretation"] = sess.maya_interpretation
            state["is_handoff_intro"] = True
            state["recommended_agents"] = []
            return state

        # 2. Check if there is a paused session for this specialist to restore
        prior = global_session_manager.get_active_or_paused_specialist_session(session_id, imperative_handoff_agent)
        if prior and prior.status == AgentSessionStatus.PAUSED:
            logger.info(f"🔄 [SPECIALIST SESSION RESTORED] Restoring paused session for '{imperative_handoff_agent}'")
            restored = global_session_manager.restore_specialist_session(session_id, imperative_handoff_agent)
            state["intent"] = "EXPLICIT_HANDOFF"
            state["target_agent"] = imperative_handoff_agent
            state["current_agent"] = imperative_handoff_agent
            state["inherited_task"] = restored.task_objective
            state["is_session_restored"] = True
            state["recommended_agents"] = []
            return state

        # 3. Direct explicit handoff without prior pending state
        prior = global_session_manager.get_active_or_paused_specialist_session(session_id, imperative_handoff_agent)
        existing_inherited = state.get("inherited_task") or (prior.task_objective if (prior and prior.task_objective) else user_input)
        logger.info(f"🎯 [AUTHORITATIVE EXPLICIT HANDOFF DETECTED] Routing to explicitly requested agent '{imperative_handoff_agent}'")
        sess = global_session_manager.create_specialist_session(
            session_id=session_id,
            agent_key=imperative_handoff_agent,
            original_request=existing_inherited,
            task_objective=existing_inherited,
            maya_interpretation={"interpreted_goal": f"User explicitly requested specialist {imperative_handoff_agent}"}
        )
        state["intent"] = "EXPLICIT_HANDOFF"
        state["target_agent"] = imperative_handoff_agent
        state["current_agent"] = imperative_handoff_agent
        state["inherited_task"] = existing_inherited
        state["is_handoff_intro"] = True
        state["recommended_agents"] = []
        return state

    # Step C: Check Explicit Return to Maya when a Specialist is Active (Precedence over active specialist task)
    if current_agent != "maya":
        is_return_to_maya = is_direct_maya_address(p_lower, matched_agent_from_norm)

        if is_return_to_maya:
            logger.info(f"🔙 [RETURN TO MAYA] User requested return to Central Companion from '{current_agent}'")
            # Pause active specialist session and generate structured debrief
            global_session_manager.pause_specialist_session(session_id)
            debrief = global_session_manager.generate_maya_debrief(session_id, current_agent)
            state["intent"] = "RETURN_TO_MAYA"
            state["target_agent"] = "maya"
            state["current_agent"] = "maya"
            state["recommended_agents"] = []
            state["maya_debrief"] = debrief.dict()
            return state

    # Step D: Pure Routing Challenge / User Re-evaluation Check (Flow 3)
    # Re-evaluates when user challenges the routing without an explicit imperative handoff
    challenge_markers = [
        "are you sure", "reconsider", "i think", "wrong agent", "instead of",
        "why did you", "why would you", "should be", "why not", "why did you connect",
        "why did you recommend", "why you actually connected", "why connected with"
    ]
    is_challenge = any(m in p_lower for m in challenge_markers)
    if is_challenge:
        logger.info(f"⚖️ [ROUTING CHALLENGE DETECTED] Routing to Maya re-evaluation engine for: '{norm_input}'")
        from backend.app.agents.hybrid_router import global_hybrid_router
        routing_result = global_hybrid_router.route_query(norm_input, history)

        state["intent"] = routing_result["intent"]
        state["target_agent"] = routing_result["target_agent"]
        state["current_agent"] = "maya"  # Maya takes back central companion control
        state["recommended_agents"] = routing_result["recommended_agents"]
        if routing_result.get("agent_response"):
            state["agent_response"] = routing_result["agent_response"]
        return state

    # Step E: General Explicit Agent Handoff / Short Name Handoff
    explicit_requested_agent = matched_agent_from_norm or registry.find_agent_by_name_or_alias(norm_input)
    if explicit_requested_agent and explicit_requested_agent != "maya":
        if len(p_lower.split()) <= 3:
            logger.info(f"🎯 [EXPLICIT SHORT HANDOFF DETECTED] Routing to explicitly requested agent '{explicit_requested_agent}'")
            state["intent"] = "EXPLICIT_HANDOFF"
            state["target_agent"] = explicit_requested_agent
            state["current_agent"] = explicit_requested_agent
            return state

    # Step E: Active Subagent Session Preservation & Specialist Switching
    if current_agent != "maya":
        switch_signals = [
            "instead", "switch to", "talk to", "speak to", "speak with", "connect me", "rather talk to",
            "connect with", "let's switch", "switch me", "stop this session", "transfer to", "transfer me", "put me through"
        ]
        has_switch_signal = any(sig in p_lower for sig in switch_signals)

        # Authoritative switching requires an explicit target specialist name/alias
        direct_name_match = matched_agent_from_norm or registry.find_agent_by_name_or_alias(norm_input)
        if direct_name_match and direct_name_match != "maya" and direct_name_match != current_agent:
            if has_switch_signal or len(p_lower.split()) <= 4:
                logger.info(f"🔄 [AGENT SWITCH DETECTED] Releasing specialist '{current_agent}' -> Activating '{direct_name_match}'")
                state["intent"] = "EXPLICIT_HANDOFF"
                state["target_agent"] = direct_name_match
                state["current_agent"] = direct_name_match
                return state

        # Subagent domain task execution: preserve active current specialist ownership
        active_sess = global_session_manager.get_active_or_paused_specialist_session(session_id, current_agent)
        if active_sess and active_sess.status == AgentSessionStatus.AWAITING_CLARIFICATION:
            state["clarification_answer"] = user_input

        if intent_meta.get("intent") == "REFERENCE_PREVIOUS_RESULT":
            state["sub_intent"] = "REFERENCE_PREVIOUS_RESULT"
        elif intent_meta.get("intent") == "FRESH_TELEMETRY":
            state["sub_intent"] = "FRESH_TELEMETRY"

        state["intent"] = "SUBAGENT_EXECUTION"
        state["target_agent"] = current_agent
        return state

    # Step E.1: Agent Roster & Availability Inquiries (How many agents, who is available, list agents)
    roster_inquiry_patterns = [
        "how many agent", "how many agents", "which agent", "which agents", "what agents",
        "available agent", "available agents", "agents available", "specialists available",
        "how many specialist", "how many specialists", "who are your agents", "tell me your agents",
        "all agents", "assign task to agent", "assign task to agents", "agents are there",
        "how many companions", "agent roster", "specialist roster", "list the agents", "list agents"
    ]
    if any(p in p_lower for p in roster_inquiry_patterns):
        logger.info(f"🏛️ [ROSTER INQUIRY DETECTED] Query '{user_input}' classified as MAYA_DIRECT roster response.")
        state["intent"] = "MAYA_DIRECT"
        state["target_agent"] = "maya"
        state["current_agent"] = "maya"
        state["recommended_agents"] = []
        return state

    # Step F: Maya Casual / Small Talk / Greetings (For Central Maya Companion)
    core_text = strip_conversational_wrappers(norm_input)
    core_p_lower = core_text.lower()

    # Check for local GPU / hardware analysis signals
    gpu_hardware_signals = [
        "gpu", "vram", "cuda", "rtx", "nvidia", "graphics card", "graphics processor",
        "gpu status", "gpu temperature", "gpu utilization", "gpu usage", "vram usage",
        "cuda status", "cuda availability", "rtx 3050", "gpu memory"
    ]
    is_gpu_hardware_req = any(re.search(r'\b' + re.escape(sig) + r'\b', p_lower) for sig in gpu_hardware_signals)

    casual_patterns = [
        "how are you", "how's it going", "good morning", "good evening", "hello", "hi", "hey",
        "what are you doing", "what is your status", "your current status", "assigned tasks",
        "what can you do", "what can you help", "what can you help me with", "how can you help",
        "what do you do", "what can i ask", "who are you", "tell me about yourself", "how do you work",
        "your role", "what is your role", "thank you", "thanks"
    ]
    
    # A query is casual ONLY if core_p_lower matches casual patterns AND it is NOT a hardware or domain task request
    has_casual = any(re.search(r'\b' + re.escape(pattern) + r'\b', core_p_lower) for pattern in casual_patterns)
    if not is_gpu_hardware_req and has_casual and (current_agent == "maya" or "maya" in p_lower or len(core_p_lower.split()) <= 3):
        state["intent"] = "MAYA_DIRECT"
        state["target_agent"] = "maya"
        state["current_agent"] = "maya"
        state["recommended_agents"] = []
        return state

    # Creating a task is Maya's own job (her task_dispatcher tool). Without this the hybrid router keyword-matches the task's
    # subject ("audit the login flow") and recommends an unrelated specialist instead of creating the task.
    # Likewise a request one of her own tools answers outright ("how healthy is the system" -> her health audit, "do you remember..." -> her memory)
    # is hers to do: recommending Atlas for it left the user with a question instead of the readings.
    from backend.app.tools.registry import triggered_tools as _own_tool_triggers
    maya_tools = (registry.get_agent_definition("maya") or {}).get("tools") or []
    if current_agent == "maya" and (TASK_REQUEST.search(p_lower) or _own_tool_triggers(user_input, maya_tools)):
        state["intent"] = "MAYA_DIRECT"
        state["target_agent"] = "maya"
        state["current_agent"] = "maya"
        state["recommended_agents"] = []
        return state

    # Step G: Hybrid Agent Routing (Flow 2: structural + text-overlap scoring + Confidence Check + Self-Correction)
    from backend.app.agents.hybrid_router import global_hybrid_router
    routing_result = global_hybrid_router.route_query(norm_input, history)

    # Conceptual Knowledge Queries (e.g. "What does GPU mean?", "What is VRAM?", "What is CUDA?", "What is quantization?")
    is_conceptual = bool(
        re.search(r'^(?:what\s+is|what\s+does|explain|define|tell\s+me\s+about)\s+(?:gpu|vram|cuda|quantization|gguf|llm)\b', p_lower.strip())
        and not re.search(r'\b(?:my|current|usage|utilization|status|temperature|high|low|oom|free|running|check|inspect)\b', p_lower)
    )
    if is_conceptual:
        state["intent"] = "CONCEPTUAL_EXPLANATION"
        state["target_agent"] = "maya" if current_agent == "maya" else current_agent
        state["recommended_agents"] = []
        return state

    # Local GPU / hardware requests route to Byte via specialist recommendation and pending handoff
    is_research_query = any(w in p_lower for w in ["latest", "news", "market", "releases", "announced", "paper", "research"])
    if is_gpu_hardware_req and not is_research_query:
        logger.info(f"💡 [SPECIALIST RECOMMENDATION] Maya identified Byte for GPU hardware task: '{user_input}'")
        handoff = global_session_manager.create_pending_handoff(
            session_id=session_id,
            source_agent="maya",
            target_agent="byte",
            original_user_request=user_input,
            maya_interpretation={
                "original_request": user_input,
                "interpreted_goal": "User wants current local GPU diagnostics, VRAM metrics, and CUDA availability.",
                "target_agent": "byte",
                "reason_for_handoff": "Byte is the specialist for GPU, VRAM and CUDA diagnostics.",
                "unresolved_questions": []
            },
            proposed_task="Inspect local GPU status, VRAM usage, and CUDA availability."
        )
        state["intent"] = "SPECIALIST_RECOMMENDATION"
        state["target_agent"] = "byte"
        state["current_agent"] = "maya"
        state["pending_handoff_id"] = handoff.handoff_id
        state["recommended_agents"] = [{
            "agent_key": "byte",
            "name": "Byte",
            "department": "Core Infrastructure",
            "role": "GPU / VRAM / CUDA Specialist",
            "reason": "GPU, VRAM and CUDA diagnostics",
            "pending_handoff_id": handoff.handoff_id
        }]
        state["agent_response"] = "Byte is the specialist for GPU, VRAM and CUDA diagnostics. Would you like me to connect you?"
        return state

    # External temporal / market research queries route to research specialist via specialist recommendation
    if is_research_query and (is_gpu_hardware_req or "llm" in p_lower or "model" in p_lower or "paper" in p_lower or "research" in p_lower):
        logger.info(f"💡 [SPECIALIST RECOMMENDATION] Maya identified Aria for research task: '{user_input}'")
        handoff = global_session_manager.create_pending_handoff(
            session_id=session_id,
            source_agent="maya",
            target_agent="aria",
            original_user_request=user_input,
            maya_interpretation={
                "original_request": user_input,
                "interpreted_goal": "User requested live external AI research and hardware developments.",
                "target_agent": "aria",
                "reason_for_handoff": "Aria is the specialist for AI research, external intelligence, and latest papers.",
                "unresolved_questions": []
            },
            proposed_task=f"Conduct live research on: {user_input}"
        )
        state["intent"] = "SPECIALIST_RECOMMENDATION"
        state["target_agent"] = "aria"
        state["current_agent"] = "maya"
        state["pending_handoff_id"] = handoff.handoff_id
        state["recommended_agents"] = [{
            "agent_key": "aria",
            "name": "Aria",
            "department": "World Intelligence Department",
            "role": "AI Research Specialist",
            "reason": "Latest research & external intelligence specialist",
            "pending_handoff_id": handoff.handoff_id
        }]
        state["agent_response"] = "Aria is our specialist for AI research and latest intelligence. Would you like me to connect you?"
        return state

    state["intent"] = routing_result["intent"]
    state["target_agent"] = routing_result["target_agent"]
    state["recommended_agents"] = routing_result["recommended_agents"]
    if routing_result.get("agent_response"):
        state["agent_response"] = routing_result["agent_response"]
    return state

    # 5. Conversation History Aware LLM Intent Matching
    history_context = ""
    if history:
        recent = history[-4:]
        history_context = "\nRecent Conversation Turns:\n" + "\n".join([
            f"- {h.get('speaker', h.get('role', 'user'))}: {h.get('message', '')}"
            for h in recent
        ])

    system_prompt = (
        "You are Maya's Intent Classifier for VELTRIX.\n"
        "Analyze user query and conversation history to classify intent:\n"
        "1. MAYA_DIRECT: Casual talk, general questions, or topics with no direct agent match.\n"
        "2. EXPLICIT_HANDOFF: User asks to connect with a specific specialist agent.\n\n"
        f"{history_context}\n\n"
        "Respond ONLY in valid JSON:\n"
        '{\n  "intent": "MAYA_DIRECT" | "EXPLICIT_HANDOFF",\n  "target_agent": "maya" | "agent_key"\n}'
    )

    try:
        response = await global_llm_provider.generate(
            prompt=user_input,
            system_prompt=system_prompt,
            temperature=0.0
        )
        if "{" in response and "}" in response:
            json_str = response[response.find("{"):response.rfind("}")+1]
            data = json.loads(json_str)
            intent = data.get("intent", "MAYA_DIRECT")
            target = data.get("target_agent", "maya").lower()

            state["intent"] = intent
            state["target_agent"] = target if target in registry.definitions else "maya"
            state["recommended_agents"] = []
            return state
    except Exception as e:
        logger.error(f"Error in intent classifier node: {e}")

    state["intent"] = "MAYA_DIRECT"
    state["target_agent"] = "maya"
    state["recommended_agents"] = []
    return state

async def subagent_tool_classifier_node(state: AgenticState) -> AgenticState:
    """Classifies specific subagent intent and selects exact required tools for target agent execution."""
    target_agent = state.get("target_agent", "maya").lower()
    user_input = state["user_input"]
    effective_task = state.get("inherited_task") if (state.get("inherited_task") and state.get("is_handoff_intro")) else user_input
    p_lower = effective_task.lower().strip()

    intent = state.get("intent", "MAYA_DIRECT")
    if target_agent == "maya":
        # Agent discovery / specialist search tools should ONLY run when user is seeking agent discovery or recommendations
        discovery_signals = [
            "who should i talk to", "which specialist", "which agent", "who can help",
            "who handles", "recommend an agent", "find a specialist", "available agents",
            "available specialists", "agent roster", "specialist roster"
        ]
        is_discovery = any(s in p_lower for s in discovery_signals) or intent == "SPECIALIST_RECOMMENDATION"

        if is_discovery:
            state["sub_intent"] = "AGENT_DISCOVERY_ROUTING"
            state["selected_tools"] = ["agent_search"]
            state["tool_execution_plan"] = "Perform agent discovery and lookup for user recommendation."
            return state
        # Anything else: default to plain conversation, then fall through to the same registry-driven tool selector the
        # specialists use, so Maya's other declared tools (task_dispatcher, system_health_audit, memory_retriever) are
        # reachable. Previously they were declared but could never be chosen.
        state["sub_intent"] = "GENERAL_MAYA_CONVERSATION"
        state["selected_tools"] = []
        state["tool_execution_plan"] = "Conversational response using Maya central companion knowledge and conversation history."

    # A request to create a task is a task, whatever words its description contains. The GPU rules below would otherwise read
    # "Create a task to check GPU temperature" as a hardware query and run a health audit instead of creating the task.
    # (checked on what the user actually typed: by this point the pipeline may have rewritten it to "Check GPU temperature")
    if target_agent == "maya" and intent == "MAYA_DIRECT" and TASK_REQUEST.search(state.get("raw_user_input") or effective_task) \
            and "task_dispatcher" in ((global_agent_registry.get_agent_definition("maya") or {}).get("tools") or []):
        state["sub_intent"] = "TASK_CREATION"
        state["selected_tools"] = ["task_dispatcher"]
        state["tool_execution_plan"] = "Create the task with the task dispatcher; the rest of the sentence is the task's description."
        return state

    if intent == "AGENT_IDENTITY":
        state["sub_intent"] = "AGENT_IDENTITY"
        state["selected_tools"] = []
        state["tool_execution_plan"] = "No tools needed: the agent describes itself from its definition."
        return state

    if intent == "CONVERSATION_CLOSE":
        state["sub_intent"] = "CONVERSATION_CLOSE"
        state["selected_tools"] = []
        state["tool_execution_plan"] = "No tools needed for conversation close."
        return state

    if state.get("is_session_restored"):
        state["sub_intent"] = "SESSION_RESTORE"
        state["selected_tools"] = []
        state["tool_execution_plan"] = "Specialist session restoration; greeting and acknowledging active task context."
        return state

    if state.get("sub_intent") in ("REFERENCE_PREVIOUS_RESULT", "CONTEXT_REFERENCE") or state.get("conversational_intent_data", {}).get("intent") in ("REFERENCE_PREVIOUS_RESULT", "CONTEXT_REFERENCE") or any(w in p_lower for w in ["remind me", "what did you find", "what were we checking", "tell me that again", "what was the number", "what were we doing"]):
        state["sub_intent"] = "REFERENCE_PREVIOUS_RESULT"
        state["selected_tools"] = []
        state["tool_execution_plan"] = "Referencing recorded session findings without tool execution."
        return state

    if state.get("sub_intent") == "CONCEPTUAL_QUESTION" or state.get("conversational_intent_data", {}).get("intent") == "CONCEPTUAL_QUESTION" or (
        bool(re.search(r'^(?:what\s+is|what\s+does|explain|define|tell\s+me\s+about)\s+(?:vram|gpu|cuda|video\s+memory)', p_lower.strip()))
        and not re.search(r'\b(?:my|current|usage|utilization|status|temperature|high|low|oom|free|running|optimize|offload|inspect|check)\b', p_lower)
    ):
        state["sub_intent"] = "CONCEPTUAL_QUESTION"
        state["selected_tools"] = []
        state["tool_execution_plan"] = "Conceptual inquiry; domain explanation without tool execution."
        return state

    target_def = global_agent_registry.get_agent_definition(target_agent) or {}
    agent_name = target_def.get("name", target_agent.capitalize())
    role = target_def.get("role", "Specialist")
    department = target_def.get("department", "General")
    available_tools = target_def.get("tools", [])
    capabilities = target_def.get("capabilities", [])

    if not available_tools:
        state["sub_intent"] = f"{target_agent.upper()}_DIRECT_RESPONSE"
        state["selected_tools"] = []
        state["tool_execution_plan"] = "No external tools declared; generating domain LLM response."
        return state

    # Specialist Hardware Telemetry Tool Guard for Byte
    if target_agent == "byte":
        conv_intent = state.get("conversational_intent_data", {}).get("intent")
        if not state.get("is_handoff_intro") and conv_intent in ("REFERENCE_PREVIOUS_RESULT", "CONTEXT_REFERENCE", "CONVERSATION_CLOSE", "SESSION_RESTORE"):
            state["sub_intent"] = conv_intent
            state["selected_tools"] = []
            state["tool_execution_plan"] = f"Answering from session findings or context without tool execution for {conv_intent}."
            return state

        if conv_intent in ("FRESH_TELEMETRY", "CUDA_CHECK"):
            state["sub_intent"] = "VRAM_TELEMETRY_ANALYSIS"
            state["selected_tools"] = ["vram_quantization_analyzer"]
            state["tool_execution_plan"] = "Execute live GPU/VRAM hardware telemetry tool for fresh telemetry query."
            return state

        gpu_terms = [
            "gpu", "vram", "cuda", "video memory", "gpu memory", "graphics card",
            "gpu utilization", "gpu usage", "vram usage", "vram utilization",
            "gpu memory usage", "rtx 3050", "rtx", "gpu resource"
        ]
        has_gpu_term = any(sig in p_lower for sig in gpu_terms)
        is_system_ram = ("system ram" in p_lower or "ram" in p_lower) and not has_gpu_term
        has_vram_signal = has_gpu_term or (any(sig in p_lower for sig in ["status", "temperature", "gpu"]) and not is_system_ram)
        is_purely_definitional = bool(
            re.search(r'^(?:what\s+is|what\s+does|explain|define|tell\s+me\s+about)\s+(?:vram|gpu|cuda|video\s+memory)', p_lower.strip())
            and not re.search(r'\b(?:my|current|usage|utilization|status|temperature|high|low|oom|free|running|optimize|offload|inspect|check)\b', p_lower)
        )
        if has_vram_signal and not is_system_ram and not is_purely_definitional:
            state["sub_intent"] = "VRAM_TELEMETRY_ANALYSIS"
            state["selected_tools"] = ["vram_quantization_analyzer"]
            state["tool_execution_plan"] = "Execute live GPU/VRAM hardware telemetry tool and synthesize natural response."
            return state

    # Unambiguous: a fenced code block plus "run / execute / test" for an agent that has the sandbox. A small model sometimes
    # describes running the code in its plan yet leaves selected_tools empty, so this case is decided by rule, not by hope.
    if "ast_code_sandbox" in available_tools and "```" in effective_task and re.search(r"\b(?:run|execute|execution|test|evaluate|try)\b", p_lower):
        state["sub_intent"] = "RUN_CODE"
        state["selected_tools"] = ["ast_code_sandbox"]
        state["tool_execution_plan"] = "Run the code block in the sandbox."
        return state

    # Explicit commands ("Run ls", "add objective: ...", "Review the code in x/") are matched by the trigger rules stored with each
    # tool in the registry. A small model sometimes answers such a request in prose and leaves selected_tools empty.
    from backend.app.tools.registry import triggered_tools
    triggered = triggered_tools(effective_task, available_tools)
    if triggered:
        state["sub_intent"] = "EXPLICIT_TOOL_REQUEST"
        state["selected_tools"] = triggered
        state["tool_execution_plan"] = "The request names these tools' actions explicitly: " + ", ".join(triggered)
        return state

    # The model chooses among the agent's tools using the registry's own descriptions (the single source of truth).
    from backend.app.tools.registry import selector_description
    tool_desc_lines = [f"- {t}: {selector_description(t)}" for t in available_tools]
    tool_desc_text = "\n".join(tool_desc_lines)

    system_prompt = (
        f"You are the Sub-Intent & Tool Selector for Agent '{agent_name}' ({role}, {department} Department).\n"
        f"Capabilities: {', '.join(capabilities)}\n"
        f"Available Tools & Scopes:\n{tool_desc_text}\n\n"
        "TASK:\n"
        "Analyze the user query and select ONLY the tools needed to accomplish the exact intent.\n"
        "RULE: when the request matches a tool's description above, that tool MUST appear in selected_tools. If your execution_plan says "
        "you will use a tool, it must be listed there. Use [] ONLY for greetings, definitions, opinions or questions no tool can answer.\n"
        "Respond ONLY in valid JSON:\n"
        '{\n  "sub_intent": "SHORT_INTENT_NAME",\n  "selected_tools": ["tool1"] or [],\n  "execution_plan": "brief plan"\n}\n'
    )

    try:
        import json
        response = await global_llm_provider.generate(
            prompt=user_input,
            system_prompt=system_prompt,
            temperature=0.0
        )
        if "{" in response and "}" in response:
            json_str = response[response.find("{"):response.rfind("}")+1]
            data = json.loads(json_str)
            state["sub_intent"] = data.get("sub_intent", f"{target_agent.upper()}_EXECUTION")
            selected = data.get("selected_tools", [])
            if isinstance(selected, list):
                state["selected_tools"] = [t for t in selected if t in available_tools]
            else:
                state["selected_tools"] = []
            state["tool_execution_plan"] = data.get("execution_plan", "Execute tools based on classified intent.")
        else:
            state["sub_intent"] = f"{target_agent.upper()}_DOMAIN_TASK"
            state["selected_tools"] = []
            state["tool_execution_plan"] = "No tools selected due to conversational or unparseable tool classification."
    except Exception as e:
        logger.error(f"Error in subagent_tool_classifier_node: {e}")
        state["sub_intent"] = f"{target_agent.upper()}_DOMAIN_TASK"
        state["selected_tools"] = []
        state["tool_execution_plan"] = "No tools selected due to classifier fallback."

    return state

async def handoff_and_execution_node(state: AgenticState) -> AgenticState:
    """Executes target agent task using classified sub-intent and selected tools with context preservation and conversation memory."""
    intent = state.get("intent", "MAYA_DIRECT")
    target_agent = state.get("target_agent", "maya").lower()
    user_input = state["user_input"]
    selected_tools = state.get("selected_tools", [])
    sub_intent = state.get("sub_intent")
    recs = state.get("recommended_agents", [])
    history = state.get("conversation_history") or []

    # Structured Execution Tracing (Internal Observability)
    logger.info(
        f"⚡ [EXECUTION TRACE] intent: {intent} → selected_agent: {target_agent} → "
        f"execution_started: True → selected_tools: {selected_tools}"
    )

    # 0. Check Temporal Knowledge Policy & External Research Execution Mode
    from backend.app.knowledge.manager import global_knowledge_manager
    is_internal_system_query = any(w in user_input.lower() for w in [
        "agent", "agents", "specialist", "specialists", "roster", "council", "maya", "task center", "veltrix",
        "how many", "who is online", "who is available", "available"
    ])
    if not is_internal_system_query and global_knowledge_manager.is_temporal_query(user_input):
        logger.info(f"🌐 [EXTERNAL RESEARCH MODE] Temporal query detected: '{user_input}'. Running research gateway...")
        from backend.app.research.engine import global_research_engine
        from backend.app.main import get_db_session
        try:
            with get_db_session() as session:
                res_research = await global_research_engine.run_quick_search(session, user_input, originating_agent=target_agent)
                synthesis = res_research.get("synthesis", "")
                if synthesis:
                    user_input += f"\n\n[Verified Research Facts (2026)]: {synthesis}"
                else:
                    user_input += "\n\n[RESEARCH NOTE: Live external web research is currently unavailable for this query. State politely to the user that live web verification is unavailable, and DO NOT output stale historical GPU releases (such as GTX 10 series/Pascal from 2016) as current releases.]"
        except Exception as e:
            logger.warning(f"🌐 [EXTERNAL RESEARCH MODE] Live research search deferred: {e}")
            user_input += "\n\n[RESEARCH NOTE: Live external web research is currently unavailable for this query. State politely to the user that live web verification is unavailable, and DO NOT output stale historical GPU releases (such as GTX 10 series/Pascal from 2016) as current releases.]"

    # 0.5. Early return on Conversation Close, and on an agent introducing itself (already answered from its definition)
    if intent in ("CONVERSATION_CLOSE", "AGENT_IDENTITY"):
        return state

    # 1. Direct Maya Response / Conceptual Explanation / Maya Casual Talk / Specialist Recommendation
    if intent == "SPECIALIST_RECOMMENDATION":
        if state.get("agent_response"):
            return state
        state["target_agent"] = "maya"
        state["current_agent"] = "maya"
        names_list = ", ".join([r["name"] for r in recs]) if recs else "a specialist"
        state["agent_response"] = f"I've identified our specialist {names_list} as the best match for your request. Would you like me to connect you?"
        return state

    if intent in ("MAYA_DIRECT", "CONCEPTUAL_EXPLANATION"):
        state["target_agent"] = "maya"
        state["current_agent"] = "maya"
        runtime = AgentRuntime("maya")
        res = await runtime.execute_task_with_tools(user_input, selected_tools=selected_tools, sub_intent=sub_intent, conversation_history=history)
        state["agent_response"] = res.get("result", "")
        # Maya's own tools (task_dispatcher, system_health_audit...) ran inside the runtime; report what they did so the API,
        # the UI's tool cards and the reply check can see it. Previously this was dropped.
        state["tool_outputs"] = res.get("tool_outputs", {}) or {}
        logger.info(f"⚡ [EXECUTION TRACE] maya_response: '{state['agent_response'][:100]}...'")
        return state

    # 2. Unavailable or Unknown Agent Requested
    if intent == "AGENT_UNAVAILABLE":
        state["target_agent"] = "maya"
        state["current_agent"] = "maya"
        state["agent_response"] = "The requested specialist is currently unavailable. I can help with what I can, or we can try again later."
        return state

    effective_task = state.get("inherited_task") if (state.get("inherited_task") and state.get("is_handoff_intro")) else user_input

    # 4. Explicit Imperative Handoff Command ("Connect me to Byte", "Switch to Shield") or Restored Specialist
    if intent in ("EXPLICIT_HANDOFF", "RESTORE_SPECIALIST") and target_agent != "maya":
        _announce_handoff(state.get("current_agent") or "maya", target_agent, intent.lower())
        state["current_agent"] = target_agent
        state["target_agent"] = target_agent
        target_def = global_agent_registry.get_agent_definition(target_agent) or {}
        agent_name = target_def.get("name", target_agent.capitalize())
        state["maya_intro"] = f"Sure thing! Connecting you with {agent_name} right now."

        runtime = AgentRuntime(target_agent)
        res = await runtime.execute_task_with_tools(
            task_description=effective_task,
            selected_tools=selected_tools,
            sub_intent=sub_intent,
            context=effective_task,
            conversation_history=history,
            session_id=state.get("session_id"),
            is_handoff_intro=state.get("is_handoff_intro", False),
            inherited_task=state.get("inherited_task"),
            maya_interpretation=state.get("maya_interpretation"),
            clarification_answer=state.get("clarification_answer"),
            is_session_restored=state.get("is_session_restored", False),
            conversational_intent=state.get("conversational_intent_data"),
        )
        state["agent_response"] = res.get("result", "")
        state["tool_outputs"] = res.get("tool_outputs", {})
        state["agent_thinking"] = res.get("agent_thinking", "")
        logger.info(f"⚡ [EXECUTION TRACE] specialist_response ({target_agent}): '{state['agent_response'][:100]}...'")
        return state

    # 5. Return to Maya with Structured Specialist Debrief
    if intent == "RETURN_TO_MAYA":
        _announce_handoff(state.get("current_agent") or "maya", "maya", "return_to_maya")
        state["target_agent"] = "maya"
        state["current_agent"] = "maya"
        debrief_dict = state.get("maya_debrief")
        if debrief_dict and debrief_dict.get("findings"):
            findings = debrief_dict["findings"]
            g_name = findings.get("gpu", "GPU")
            v_used = findings.get("vram_used")
            v_tot = findings.get("vram_total")
            temp = findings.get("temperature")
            cuda = findings.get("cuda")

            parts = [f"Welcome back! {debrief_dict.get('specialist', 'The specialist').capitalize()} reported that"]
            if g_name and v_used and v_tot:
                parts.append(f"your {g_name} is active with {v_used} GB of {v_tot} GB VRAM in use")
            elif g_name:
                parts.append(f"your {g_name} status was verified")
            if temp:
                parts.append(f"at {temp}°C")
            if cuda:
                parts.append("with CUDA available")
            parts.append(". I've resumed central companion control. How can I assist you next?")
            state["agent_response"] = " ".join(parts).replace(" .", ".")
        else:
            state["agent_response"] = "I'm right here with you! I've taken back central companion control while supervising our 38 agents. How can I assist you next?"
        return state

    # 6. Specialist Domain Task Execution (SPECIALIST_EXECUTION / SUBAGENT_EXECUTION / EXTERNAL_RESEARCH)
    _announce_handoff(state.get("current_agent") or "maya", target_agent, intent.lower())
    state["current_agent"] = target_agent
    state["target_agent"] = target_agent
    state["maya_intro"] = None
    runtime = AgentRuntime(target_agent)
    res = await runtime.execute_task_with_tools(
        task_description=effective_task,
        selected_tools=selected_tools,
        sub_intent=sub_intent,
        conversation_history=history,
        session_id=state.get("session_id"),
        is_handoff_intro=state.get("is_handoff_intro", False),
        inherited_task=state.get("inherited_task"),
        maya_interpretation=state.get("maya_interpretation"),
        clarification_answer=state.get("clarification_answer"),
        is_session_restored=state.get("is_session_restored", False),
        conversational_intent=state.get("conversational_intent_data"),
    )
    state["agent_response"] = res.get("result", "")
    state["tool_outputs"] = res.get("tool_outputs", {})
    state["agent_thinking"] = res.get("agent_thinking", "")
    logger.info(f"⚡ [EXECUTION TRACE] tool_outputs: {state['tool_outputs']} → specialist_response ({target_agent}): '{state['agent_response'][:100]}...'")
    return state

async def concise_formatter_node(state: AgenticState) -> AgenticState:
    """Formats agent response into a human-like conversational turn, extracts emotion tags, and cleans TTS voiceline."""
    raw = state.get("agent_response", "")
    target_agent = state.get("target_agent", "maya")
    if state.get("intent") == "AGENT_IDENTITY":
        state["emotion"] = "warm_empathic"          # facts from the definition: no rewriting, no truncation, nothing to guard
        return state

    # Extract dynamic emotion tag (e.g. [emotion: cheerful])
    emotion_match = re.search(r'\[emotion:\s*([a-zA-Z_]+)\]', raw, re.IGNORECASE)
    if emotion_match:
        detected_emotion = emotion_match.group(1).lower().strip()
        # Strip emotion tag so it never reaches the UI
        raw = re.sub(r'\[emotion:\s*[^\]]+\]\s*', '', raw).strip()
    else:
        detected_emotion = "warm_empathic"
    state["emotion"] = detected_emotion

    from backend.app.voice.conversational_formatter import global_conversational_formatter
    min_sentences = 1 if (state.get("intent") == "CONVERSATION_CLOSE" or len(raw.split(".")) <= 2) else 2
    res = global_conversational_formatter.format_human_conversational_turn(raw, agent_key=target_agent, min_sentences=min_sentences, max_sentences=4)
    state["agent_response"] = res["conversational_text"]

    # Compare what the reply says with what the tools actually did, and correct it if they disagree.
    from backend.app.agents.reply_guard import apply_honesty_notes
    definition = global_agent_registry.get_agent_definition(target_agent) or {}
    state["agent_response"] = apply_honesty_notes(state["agent_response"], state.get("tool_outputs"), bool(definition.get("tools")), definition.get("tools") or [])
    return state

async def auditor_node(state: AgenticState) -> AgenticState:
    """Generates Maya silent audit log."""
    agent_key = state.get("target_agent", "maya")
    target_def = global_agent_registry.get_agent_definition(agent_key)
    agent_name = target_def.get("name", agent_key.capitalize()) if target_def else agent_key.capitalize()
    
    if agent_key == "maya":
        state["maya_silent_audit"] = "Maya Central Companion: Auditing interaction and maintaining ready standby."
    else:
        state["maya_silent_audit"] = f"Maya Personal Assistant Supervisor: Connected user to [{agent_name.upper()}]. Auditing execution quality."

    return state

# --- Build LangGraph DAG Graph ---
def _staged(stage: str, label: str, node):
    """Wrap a node so entering it is announced on the run's event stream (no-op outside a run)."""
    async def wrapper(state):
        run_events.emit("stage.entered", stage=stage, label=label)
        return await node(state)
    wrapper.__name__ = node.__name__
    return wrapper


def _announce_handoff(previous: str, target: str, reason: str) -> None:
    if previous and target and previous.lower() != target.lower():
        run_events.emit("agent.handoff", **{"from": previous.lower(), "to": target.lower(), "reason": reason})


builder = StateGraph(AgenticState)
builder.add_node("intent_classifier", _staged("classify", "Understanding the request", intent_classifier_node))
builder.add_node("subagent_tool_classifier", _staged("plan_tools", "Choosing tools", subagent_tool_classifier_node))
builder.add_node("handoff_and_execution", _staged("execute", "Working on it", handoff_and_execution_node))
builder.add_node("concise_formatter", _staged("format", "Writing the reply", concise_formatter_node))
builder.add_node("auditor", _staged("audit", "Checking the result", auditor_node))

builder.set_entry_point("intent_classifier")
builder.add_edge("intent_classifier", "subagent_tool_classifier")
builder.add_edge("subagent_tool_classifier", "handoff_and_execution")
builder.add_edge("handoff_and_execution", "concise_formatter")
builder.add_edge("concise_formatter", "auditor")
builder.add_edge("auditor", END)

langgraph_agentic_workflow = builder.compile()
