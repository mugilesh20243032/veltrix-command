import json
import logging
from typing import Dict, Any, Optional, List

logger = logging.getLogger(__name__)

class ContextCompiler:
    """
    Assembles a compact, relevant context block for the specialist agent LLM prompt.
    Avoids dumping raw, unbounded session histories or unneeded metadata.
    """

    @staticmethod
    def compile_specialist_context(
        agent_key: Optional[str] = None,
        definition: Optional[Dict[str, Any]] = None,
        agent_session: Optional[Any] = None,
        current_request: str = "",
        conversational_intent: Optional[Dict[str, Any]] = None,
        tool_outputs: Optional[Dict[str, Any]] = None,
        is_handoff_intro: bool = False,
        is_session_restored: bool = False,
        session: Optional[Any] = None,
        turn_intent: Optional[str] = None,
        is_restoration: bool = False,
        **kwargs
    ) -> str:
        """
        Compiles curated domain context for an active specialist agent.
        """
        active_sess = session or agent_session
        actual_key = (agent_key or (active_sess.agent_key if active_sess else "specialist")).lower()
        actual_def = definition or {}
        agent_name = actual_def.get("name", actual_key.capitalize())
        role = actual_def.get("role", "Specialist")
        dept = actual_def.get("department", "Domain Execution")

        blocks = []

        # 1. Specialist Identity Header
        blocks.append(f"[ACTIVE SPECIALIST: {agent_name}]\n• Role: {role} ({dept} Department)")

        # 2. Session Context (if active AgentSession exists)
        if active_sess:
            session_block = [
                f"[CURRENT SPECIALIST SESSION]",
                f"• Task Objective: {active_sess.task_objective}",
                f"• Original User Request: {active_sess.original_request}"
            ]
            if active_sess.maya_interpretation:
                if isinstance(active_sess.maya_interpretation, dict):
                    interp_str = active_sess.maya_interpretation.get("interpreted_goal") or json.dumps(active_sess.maya_interpretation)
                else:
                    interp_str = str(active_sess.maya_interpretation)
                session_block.append(f"• Maya's Interpretation: {interp_str}")

            # Latest verified domain findings
            if active_sess.latest_findings:
                clean_findings = {}
                for k, v in active_sess.latest_findings.items():
                    if k not in ("telemetry_timestamp",) and v is not None:
                        clean_findings[k] = v
                if clean_findings:
                    findings_lines = [f"  - {k.upper() if k in ('cuda', 'gpu', 'vram') else k}: {v}" for k, v in clean_findings.items()]
                    session_block.append("• Latest Verified Findings:\n" + "\n".join(findings_lines))

            blocks.append("\n".join(session_block))

        # 3. Verified Tool Data (if executed in this turn)
        if tool_outputs and any(tool_outputs.values()):
            tool_lines = []
            for t_name, t_val in tool_outputs.items():
                if isinstance(t_val, dict):
                    clean_dict = {k: v for k, v in t_val.items() if k not in ("status", "executor", "id") and v}
                    tool_lines.append(f"• {t_name}: {json.dumps(clean_dict, default=str)}")
                else:
                    tool_lines.append(f"• {t_name}: {t_val}")
            if tool_lines:
                blocks.append("[VERIFIED LIVE TOOL DATA]\n" + "\n".join(tool_lines))

        # 4. Turn Intent & Behavioral Guidelines
        intent_name = conversational_intent.get("intent", "STANDARD_TURN") if conversational_intent else "STANDARD_TURN"
        guidelines = [
            f"[TURN INTENT & EXECUTION GUIDELINES]",
            f"• Current Intent: {intent_name}",
            f"• Current Request: {current_request}"
        ]

        if intent_name == "CONVERSATION_CLOSE":
            guidelines.append(
                "• CRITICAL INSTRUCTION: The user is closing or thanking you for the conversation. "
                "Respond with a brief, polite closing (e.g. 'You're welcome.' or 'You're welcome! I am here if you need anything else.'). "
                "DO NOT dump or repeat telemetry or hardware data."
            )
        elif intent_name == "CUDA_CHECK":
            guidelines.append(
                "• CRITICAL INSTRUCTION: The user is asking ONLY about CUDA availability. "
                "State directly whether CUDA is available on the device (e.g. 'Yes — CUDA is available on your NVIDIA GeForce RTX 3050.'). "
                "DO NOT dump VRAM usage, temperature, or GPU compute utilization unless specifically requested."
            )
        elif intent_name == "FRESH_TELEMETRY":
            guidelines.append(
                "• CRITICAL INSTRUCTION: Answer ONLY the specific metric the user requested. "
                "If they asked about temperature, report only the temperature. "
                "If they asked about VRAM, report only VRAM used and total. "
                "If they asked about GPU compute utilization, report only GPU compute percentage."
            )
        elif intent_name == "CONTEXT_REFERENCE":
            guidelines.append(
                "• CRITICAL INSTRUCTION: The user is asking what task or status was being checked (e.g. 'What were we checking?'). "
                "Recall the task objective and context primarily (e.g. 'We were checking your GPU\\'s VRAM usage and temperature, along with CUDA availability. Those were the readings from our previous check.'). "
                "DO NOT describe historical values as current live values."
            )
        elif intent_name == "REFERENCE_PREVIOUS_RESULT":
            guidelines.append(
                "• CRITICAL INSTRUCTION: The user is asking for a specific previous metric (e.g. 'What was the VRAM usage?'). "
                "Return the previous value and explicitly label it as previous/historical (e.g. 'From our previous check, your GPU was using 0.35 GB of 4.0 GB VRAM.'). "
                "DO NOT present historical readings as current live telemetry without qualifying them as previous."
            )
        elif is_session_restored or intent_name == "SESSION_RESTORE":
            guidelines.append(
                f"• INSTRUCTION: Acknowledge resuming the session warmly as {agent_name} with ongoing context (e.g. 'Welcome back! I\\'ve resumed our GPU diagnostics session. What would you like to check next?'). "
                f"DO NOT state previous findings as if they are fresh live telemetry right now, and do not dump all previous stats unless the user asks for a reminder."
            )
        elif is_handoff_intro:
            guidelines.append(
                f"• INSTRUCTION: Introduce yourself concisely as {agent_name} and address the user's initial request directly with the verified tool data (e.g. 'Hi, I\\'m Byte. You\\'re currently using...'). "
                f"Be direct and natural. Do NOT use canned generic openings like 'I understand you are curious about...'."
            )

        # Metric Precision & Conciseness Guard
        guidelines.append(
            "• METRIC PRECISION & NATURALISM RULES:\n"
            "  1. GPU compute utilization represents compute activity percentage (e.g. 'GPU compute utilization is 82%').\n"
            "  2. VRAM usage represents memory consumed relative to total GPU memory (e.g. 'You're using 2.4 GB of 4.0 GB VRAM (60%)').\n"
            "  3. NEVER equate GPU compute utilization with VRAM utilization. They are distinct metrics.\n"
            "  4. Never write a phrase like '2.4 GB out of 4.0 GB of VRAM, which is at 88% utilization' because 88% is compute utilization, not VRAM percentage.\n"
            "  5. Answer directly and concisely (1-3 sentences).\n"
            "  6. Do NOT use canned generic openings like 'Hi there! It sounds like you are curious about...'."
        )

        blocks.append("\n".join(guidelines))

        return "\n\n".join(blocks)

global_context_compiler = ContextCompiler()
