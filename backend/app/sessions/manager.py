import logging
import threading
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime, timezone, timedelta
from backend.app.sessions.models import (
    PendingHandoff,
    PendingHandoffStatus,
    AgentSession,
    AgentSessionStatus,
    ToolExecutionRecord,
    TrajectoryEvent,
    utc_now
)

logger = logging.getLogger(__name__)

class SessionManager:
    """
    Authoritative Backend Session and Handoff Manager.
    Manages:
    1. Active agent per conversation session.
    2. Pending specialist handoffs with original task context.
    3. Formal persistent AgentSession objects with tool history and latest findings.
    4. Structured Maya debrief on return to central companion.
    5. Specialist session restoration when returning to prior specialists.
    6. Learning-ready trajectory event recording.
    """
    def __init__(self):
        self._lock = threading.RLock()
        # session_id -> active agent key (defaults to 'maya')
        self._active_agents: Dict[str, str] = {}
        # session_id -> PendingHandoff
        self._pending_handoffs: Dict[str, PendingHandoff] = {}
        # (session_id, agent_key) -> AgentSession
        self._specialist_sessions: Dict[Tuple[str, str], AgentSession] = {}
        # session_id -> active specialist key if in specialist mode
        self._active_specialist_keys: Dict[str, str] = {}
        # session_id -> List[Dict[str, str]] conversation history
        self._conversation_histories: Dict[str, List[Dict[str, str]]] = {}
        # session_id -> List[TrajectoryEvent]
        self._trajectory_events: Dict[str, List[TrajectoryEvent]] = {}
        # session_id -> turn counter
        self._turn_counters: Dict[str, int] = {}
        # trajectory_id -> deterministic creation sequence counter
        self._trajectory_seq_counters: Dict[str, int] = {}
        # sessions whose turn counter has been reconciled with persisted trajectories
        self._seeded_sessions: set = set()
        self._seed_lock = threading.Lock()
        # session_id -> the user who started it. Whoever uses a session id first owns it; nobody else may use it.
        self._owners: Dict[str, str] = {}

    def claim(self, session_id: str, user_id: str) -> bool:
        """Record user_id as the owner of a new session, or confirm an existing owner. False when another user owns it."""
        with self._lock:
            return self._owners.setdefault(session_id, user_id) == user_id

    def owner_of(self, session_id: str) -> Optional[str]:
        return self._owners.get(session_id)

    # --- Property views for backwards compatibility ---
    @property
    def connected_agents_view(self) -> Dict[str, str]:
        return self._active_agents

    @property
    def conversation_history_view(self) -> Dict[str, List[Dict[str, str]]]:
        return self._conversation_histories

    # --- Active Agent Management ---
    def get_active_agent(self, session_id: str) -> str:
        with self._lock:
            return self._active_agents.get(session_id, "maya")

    def set_active_agent(self, session_id: str, agent_key: str):
        with self._lock:
            k = (agent_key or "maya").strip().lower()
            self._active_agents[session_id] = k
            if k != "maya":
                self._active_specialist_keys[session_id] = k
            logger.info(f"🔄 [SESSION MANAGER] Session '{session_id}' active agent set to '{k}'")

    # --- Pending Handoff Lifecycle ---
    def create_pending_handoff(
        self,
        session_id: str,
        source_agent: str,
        target_agent: str,
        original_user_request: str,
        maya_interpretation: str,
        proposed_task: str,
        relevant_context: Optional[Dict[str, Any]] = None,
        ttl_seconds: int = 300
    ) -> PendingHandoff:
        with self._lock:
            target = target_agent.strip().lower()
            m_interp = maya_interpretation.strip() if isinstance(maya_interpretation, str) else maya_interpretation
            handoff = PendingHandoff(
                session_id=session_id,
                source_agent=source_agent.strip().lower(),
                target_agent=target,
                original_user_request=original_user_request.strip(),
                maya_interpretation=m_interp,
                proposed_task=proposed_task.strip(),
                relevant_context=relevant_context or {},
                created_at=utc_now(),
                expires_at=utc_now() + timedelta(seconds=ttl_seconds),
                status=PendingHandoffStatus.PENDING
            )
            self._pending_handoffs[session_id] = handoff
            self.record_trajectory_event(
                session_id=session_id,
                agent_key=source_agent,
                event_type="HANDOFF_RECOMMENDED",
                action=f"Recommended handoff to {target}",
                observation={
                    "target_agent": target,
                    "proposed_task": proposed_task,
                    "handoff_id": handoff.handoff_id
                }
            )
            logger.info(
                f"📋 [PENDING HANDOFF CREATED] Session '{session_id}': Maya -> {target.upper()} "
                f"for task: '{proposed_task[:80]}...'"
            )
            return handoff

    def get_pending_handoff(self, session_id_or_handoff_id: str) -> Optional[PendingHandoff]:
        with self._lock:
            handoff = self._pending_handoffs.get(session_id_or_handoff_id)
            if not handoff:
                for h in self._pending_handoffs.values():
                    if h.handoff_id == session_id_or_handoff_id:
                        handoff = h
                        break
            if handoff:
                if handoff.is_expired():
                    handoff.status = PendingHandoffStatus.EXPIRED
                    logger.info(f"⏳ [PENDING HANDOFF EXPIRED] Handoff {handoff.handoff_id} expired.")
                    return None
                if handoff.status != PendingHandoffStatus.PENDING:
                    return None
            return handoff

    def accept_pending_handoff(
        self,
        session_id_or_handoff_id: str,
        target_agent: Optional[str] = None
    ) -> Optional[AgentSession]:
        """
        Accepts the pending handoff, transitions to active SpecialistSession,
        and transfers the original task and Maya's interpretation.
        """
        with self._lock:
            handoff = self._pending_handoffs.get(session_id_or_handoff_id)
            if not handoff:
                for h in self._pending_handoffs.values():
                    if h.handoff_id == session_id_or_handoff_id:
                        handoff = h
                        break

            if not handoff or handoff.is_expired() or handoff.status != PendingHandoffStatus.PENDING:
                logger.warning(f"⚠️ [HANDOFF ACCEPT REJECTED] No valid pending handoff for '{session_id_or_handoff_id}'.")
                return None

            if target_agent and target_agent.strip().lower() != handoff.target_agent:
                logger.warning(
                    f"⚠️ [HANDOFF ACCEPT REJECTED] Target agent mismatch: expected '{handoff.target_agent}', "
                    f"got '{target_agent}'."
                )
                return None

            # Mark handoff accepted
            handoff.status = PendingHandoffStatus.ACCEPTED
            agent_key = handoff.target_agent
            session_id = handoff.session_id

            # Create or activate formal AgentSession
            session_key = (session_id, agent_key)
            session = self._specialist_sessions.get(session_key)
            if not session:
                session = AgentSession(
                    session_id=session_id,
                    agent_key=agent_key,
                    original_request=handoff.original_user_request,
                    task_objective=handoff.proposed_task,
                    maya_interpretation=handoff.maya_interpretation,
                    status=AgentSessionStatus.ACTIVE,
                    created_at=utc_now(),
                    updated_at=utc_now()
                )
                self._specialist_sessions[session_key] = session
                self.record_trajectory_event(
                    session_id=session_id,
                    agent_key=agent_key,
                    event_type="SESSION_CREATED",
                    action=f"Created specialist session for {agent_key}",
                    observation={"task": handoff.proposed_task}
                )
            else:
                # Update existing session with new task objective
                session.original_request = handoff.original_user_request
                session.task_objective = handoff.proposed_task
                session.maya_interpretation = handoff.maya_interpretation
                session.status = AgentSessionStatus.ACTIVE
                session.updated_at = utc_now()

            # Set active connected agent
            self.set_active_agent(session_id, agent_key)
            self._active_specialist_keys[session_id] = agent_key

            self.record_trajectory_event(
                session_id=session_id,
                agent_key=agent_key,
                event_type="HANDOFF_ACCEPTED",
                action=f"Human accepted handoff to {agent_key}",
                observation={
                    "original_request": handoff.original_user_request,
                    "task_objective": handoff.proposed_task
                }
            )
            self.record_trajectory_event(
                session_id=session_id,
                agent_key=agent_key,
                event_type="SESSION_ACTIVATED",
                action=f"Activated specialist session {agent_key}"
            )
            logger.info(
                f"✅ [HANDOFF ACCEPTED] Session '{session_id}': Created/activated specialist session for {agent_key.upper()} "
                f"with original request: '{handoff.original_user_request}'"
            )
            return session

    def reject_pending_handoff(self, session_id: str) -> bool:
        with self._lock:
            handoff = self._pending_handoffs.get(session_id)
            if handoff and handoff.status == PendingHandoffStatus.PENDING:
                handoff.status = PendingHandoffStatus.REJECTED
                logger.info(f"🚫 [PENDING HANDOFF REJECTED] Session '{session_id}' handoff rejected by user.")
                return True
            return False

    # --- AgentSession Lifecycle & Context ---
    def get_active_specialist_session(self, session_id: str, agent_key: Optional[str] = None) -> Optional[AgentSession]:
        with self._lock:
            key = agent_key or self._active_specialist_keys.get(session_id) or self._active_agents.get(session_id)
            if not key or key == "maya":
                return None
            return self._specialist_sessions.get((session_id, key.strip().lower()))

    def get_active_or_paused_specialist_session(self, session_id: str, agent_key: Optional[str] = None) -> Optional[AgentSession]:
        with self._lock:
            key = agent_key or self._active_specialist_keys.get(session_id) or self._active_agents.get(session_id)
            if not key or key == "maya":
                return None
            return self._specialist_sessions.get((session_id, key.strip().lower()))

    def get_specialist_session(self, session_id_or_specialist_id: str, agent_key: Optional[str] = None) -> Optional[AgentSession]:
        with self._lock:
            if agent_key:
                return self._specialist_sessions.get((session_id_or_specialist_id, agent_key.strip().lower()))
            for (s_id, a_key), sess in self._specialist_sessions.items():
                if s_id == session_id_or_specialist_id or sess.specialist_session_id == session_id_or_specialist_id:
                    return sess
            return None

    def create_specialist_session(
        self,
        session_id: str,
        agent_key: str,
        original_request: str = "",
        task_objective: str = "",
        maya_interpretation: Any = None
    ) -> AgentSession:
        return self.get_or_create_specialist_session(
            session_id=session_id,
            agent_key=agent_key,
            original_request=original_request,
            task_objective=task_objective or original_request,
            maya_interpretation=str(maya_interpretation) if maya_interpretation else ""
        )

    def check_clarification_needed(self, task_description: str, agent_key: str) -> Dict[str, Any]:
        """Determines if specialist requires clarification before tool execution."""
        p_lower = (task_description or "").lower()
        if agent_key.lower() == "byte":
            requires_model = any(phrase in p_lower for phrase in [
                "run my model", "run model locally", "can i run my model", "whether i can run my model", "run my local model", "analyze my model's vram", "run the model"
            ])
            has_model_name = any(m in p_lower for m in ["qwen", "llama", "deepseek", "mistral", "phi", "gemma", "7b", "8b", "14b", "32b", "70b"])
            if requires_model and not has_model_name:
                return {
                    "needed": True,
                    "question": "Which model are you planning to run?"
                }
        return {"needed": False}

    def set_clarification_needed(self, session_id: str, agent_key: str, question: str):
        with self._lock:
            k = agent_key.strip().lower()
            session = self._specialist_sessions.get((session_id, k))
            if session:
                session.status = AgentSessionStatus.AWAITING_CLARIFICATION
                session.clarification_question = question
                if question not in session.unresolved_questions:
                    session.unresolved_questions.append(question)
                session.updated_at = utc_now()
                self.record_trajectory_event(
                    session_id=session_id,
                    agent_key=k,
                    event_type="CLARIFICATION_REQUESTED",
                    action=f"Requested clarification: {question}",
                    observation={"clarification_question": question}
                )
                logger.info(f"❓ [CLARIFICATION NEEDED] Session '{session_id}': Specialist {k.upper()} asks '{question}'")


    def get_or_create_specialist_session(
        self,
        session_id: str,
        agent_key: str,
        original_request: str = "",
        task_objective: str = "",
        maya_interpretation: str = ""
    ) -> AgentSession:
        with self._lock:
            k = agent_key.strip().lower()
            session_tuple = (session_id, k)
            session = self._specialist_sessions.get(session_tuple)
            if not session:
                session = AgentSession(
                    session_id=session_id,
                    agent_key=k,
                    original_request=original_request,
                    task_objective=task_objective or original_request,
                    maya_interpretation=maya_interpretation,
                    status=AgentSessionStatus.ACTIVE,
                    created_at=utc_now(),
                    updated_at=utc_now()
                )
                self._specialist_sessions[session_tuple] = session
                self.record_trajectory_event(
                    session_id=session_id,
                    agent_key=k,
                    event_type="SESSION_CREATED",
                    action=f"Auto-created session for {k}"
                )
            else:
                if original_request and not session.original_request:
                    session.original_request = original_request
                if task_objective and not session.task_objective:
                    session.task_objective = task_objective
                if maya_interpretation and not session.maya_interpretation:
                    session.maya_interpretation = maya_interpretation
                session.status = AgentSessionStatus.ACTIVE
                session.updated_at = utc_now()

            self._active_specialist_keys[session_id] = k
            return session

    def pause_specialist_session(self, session_id: str, agent_key: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """
        Pauses the active specialist session when returning to Maya, generates
        a structured debrief, and resets the active agent to Maya.
        """
        with self._lock:
            k = agent_key or self._active_specialist_keys.get(session_id) or self._active_agents.get(session_id)
            if not k or k == "maya":
                self.set_active_agent(session_id, "maya")
                return None

            k = k.strip().lower()
            session = self._specialist_sessions.get((session_id, k))
            debrief: Dict[str, Any] = {
                "specialist": k,
                "task": session.task_objective if session else "Domain assistance",
                "status": "completed" if (session and session.tool_history) else "in_progress",
                "findings": session.latest_findings if session else {},
                "actions_taken": [t.tool_name for t in session.tool_history] if session else [],
                "tool_count": len(session.tool_history) if session else 0,
                "unresolved_items": [session.clarification_question] if (session and session.clarification_question) else []
            }

            if session:
                session.status = AgentSessionStatus.PAUSED
                session.debrief = debrief
                session.updated_at = utc_now()

            self.set_active_agent(session_id, "maya")
            self.record_trajectory_event(
                session_id=session_id,
                agent_key=k,
                event_type="SESSION_PAUSED",
                action=f"Paused specialist session for {k}",
                observation=debrief
            )
            self.record_trajectory_event(
                session_id=session_id,
                agent_key="maya",
                event_type="MAYA_RESUMED",
                action="Maya resumed central companion control with specialist debrief"
            )
            logger.info(f"⏸️ [SESSION PAUSED] Session '{session_id}': Paused {k.upper()} and generated structured debrief.")
            return debrief

    def generate_maya_debrief(self, session_id: str, agent_key: Optional[str] = None):
        """Generates structured debrief object for Maya when returning from specialist."""
        with self._lock:
            k = (agent_key or self._active_specialist_keys.get(session_id) or "specialist").strip().lower()
            session = self._specialist_sessions.get((session_id, k))
            findings = {}
            if session and session.latest_findings:
                findings = dict(session.latest_findings)
            # Normalize findings keys for Maya
            if "gpu_name" in findings and "gpu" not in findings:
                findings["gpu"] = findings["gpu_name"]
            if "vram_used_gb" in findings and "vram_used" not in findings:
                findings["vram_used"] = findings["vram_used_gb"]
            if "vram_total_gb" in findings and "vram_total" not in findings:
                findings["vram_total"] = findings["vram_total_gb"]
            if "temperature_c" in findings and "temperature" not in findings:
                findings["temperature"] = findings["temperature_c"]
            if "cuda" not in findings:
                try:
                    import torch
                    if torch.cuda.is_available():
                        findings["cuda"] = "Available"
                except Exception:
                    pass

            debrief = {
                "specialist": k,
                "task": session.task_objective if session else "Domain assistance",
                "status": "completed" if (session and session.tool_history) else "in_progress",
                "findings": findings,
                "actions_taken": [t.tool_name for t in session.tool_history] if session else [],
                "unresolved_items": [session.clarification_question] if (session and session.clarification_question) else []
            }

            class DebriefResult(dict):
                def dict(self):
                    return dict(self)

            return DebriefResult(debrief)

    def restore_specialist_session(self, session_id: str, agent_key: str) -> Optional[AgentSession]:
        """
        Restores a previously paused specialist session with all prior context,
        tool results, and task state intact.
        """
        with self._lock:
            k = agent_key.strip().lower()
            session = self._specialist_sessions.get((session_id, k))
            if session:
                session.status = AgentSessionStatus.ACTIVE
                session.updated_at = utc_now()
                self.set_active_agent(session_id, k)
                self._active_specialist_keys[session_id] = k
                self.record_trajectory_event(
                    session_id=session_id,
                    agent_key=k,
                    event_type="SESSION_ACTIVATED",
                    action=f"Restored prior session for {k}",
                    observation={"task": session.task_objective, "prior_tools": len(session.tool_history)}
                )
                logger.info(f"🔄 [SESSION RESTORED] Session '{session_id}': Restored prior session for {k.upper()}.")
                return session
            return None

    # --- Tool Result Persistence ---
    def record_tool_execution(
        self,
        session_id: str,
        agent_key: str,
        tool_name: str,
        arguments: Dict[str, Any],
        result: Dict[str, Any],
        status: str = "SUCCESS",
        duration_ms: float = 0.0,
        is_volatile: bool = False,
        execution_duration_ms: Optional[float] = None,
        **kwargs
    ) -> ToolExecutionRecord:
        with self._lock:
            eff_duration = execution_duration_ms if execution_duration_ms is not None else duration_ms
            session = self.get_or_create_specialist_session(session_id, agent_key)
            record = ToolExecutionRecord(
                tool_name=tool_name,
                arguments=arguments,
                result=result,
                status=status,
                is_volatile=is_volatile,
                timestamp=utc_now(),
                execution_duration_ms=eff_duration
            )
            session.tool_history.append(record)

            # Extract structured key findings for fast context access
            if tool_name == "vram_quantization_analyzer":
                vram_status = result.get("vram_status") or {}
                cuda_avail = result.get("cuda_available")
                if cuda_avail is None and isinstance(vram_status, dict):
                    cuda_avail = vram_status.get("cuda_available")
                if isinstance(vram_status, dict):
                    findings_update = {
                        "gpu_name": vram_status.get("name"),
                        "vram_used_gb": vram_status.get("memory_used_gb"),
                        "vram_total_gb": vram_status.get("memory_total_gb"),
                        "utilization_percent": vram_status.get("utilization_percent"),
                        "temperature_c": vram_status.get("temperature_c"),
                        "telemetry_timestamp": utc_now().isoformat()
                    }
                    if cuda_avail is not None:
                        findings_update["cuda_available"] = bool(cuda_avail)
                        findings_update["cuda"] = "Available" if cuda_avail else "Unavailable"
                    session.latest_findings.update(findings_update)
            elif "search_results" in result:
                res_list = result.get("search_results") or []
                session.latest_findings["web_research_count"] = len(res_list)
                session.latest_findings["last_search_query"] = result.get("query", "")

            session.updated_at = utc_now()
            self.record_trajectory_event(
                session_id=session_id,
                agent_key=agent_key,
                event_type="TOOL_COMPLETED" if status.upper() == "SUCCESS" else "TOOL_FAILED",
                action=f"Executed tool {tool_name}",
                tool_name=tool_name,
                tool_arguments=arguments,
                tool_result=result,
                outcome=status
            )
            return record

    # --- Clarification Gate Management ---
    def set_clarification_question(self, session_id: str, agent_key: str, question: str):
        with self._lock:
            session = self.get_or_create_specialist_session(session_id, agent_key)
            session.status = AgentSessionStatus.AWAITING_CLARIFICATION
            session.clarification_question = question
            session.updated_at = utc_now()
            self.record_trajectory_event(
                session_id=session_id,
                agent_key=agent_key,
                event_type="CLARIFICATION_REQUESTED",
                action="Requested clarification from user",
                observation={"question": question}
            )
            logger.info(f"❓ [CLARIFICATION REQUESTED] Session '{session_id}' ({agent_key}): '{question}'")

    def resolve_clarification(self, session_id: str, agent_key: str, answer: str):
        with self._lock:
            k = agent_key.strip().lower()
            session = self._specialist_sessions.get((session_id, k)) or self.get_active_specialist_session(session_id, k)
            if session:
                session.status = AgentSessionStatus.ACTIVE
                session.task_objective += f" (User specified: {answer})"
                session.clarification_question = None
                session.unresolved_questions = []
                session.conversation_context.append({
                    "role": "user",
                    "clarification_answer": answer,
                    "timestamp": utc_now().isoformat()
                })
                session.updated_at = utc_now()
                self.record_trajectory_event(
                    session_id=session_id,
                    agent_key=k,
                    event_type="CLARIFICATION_RECEIVED",
                    action=f"Incorporated user clarification: {answer}",
                    observation={"clarification_answer": answer},
                    input_text=answer
                )
                logger.info(f"💡 [CLARIFICATION RESOLVED] Session '{session_id}' ({k}): Updated objective with '{answer}'")

    # --- Trajectory Tracing (Learning-Ready) ---
    def _ensure_seeded(self, session_id: str) -> None:
        """Resume turn numbering after a restart. Trajectory ids are '<session>_t<turn>' and the turn counter
        is in memory, so a reused session id (e.g. 'anon_session') would restart at turn 1 and collide with
        rows already stored. Read the highest persisted turn once per session and continue after it."""
        if session_id in self._seeded_sessions:
            return
        with self._seed_lock:
            if session_id in self._seeded_sessions:
                return
            try:
                from backend.app.persistence.service import global_trajectory_persistence
                persisted = global_trajectory_persistence.max_turn_for_session(session_id)
            except Exception as exc:
                logger.warning(f"Turn-counter seeding skipped for '{session_id}': {exc}")
                persisted = 0
            with self._lock:
                if persisted and self._turn_counters.get(session_id, 0) <= persisted:
                    self._turn_counters[session_id] = persisted + 1
                self._seeded_sessions.add(session_id)

    def record_trajectory_event(
        self,
        session_id: str,
        agent_key: str,
        event_type: str,
        input_text: Optional[str] = None,
        action: Optional[str] = None,
        observation: Optional[Dict[str, Any]] = None,
        tool_name: Optional[str] = None,
        tool_arguments: Optional[Dict[str, Any]] = None,
        tool_result: Optional[Dict[str, Any]] = None,
        outcome: Optional[str] = None,
        user_input: Optional[str] = None,
        agent_response: Optional[str] = None,
        tool_outputs: Optional[Dict[str, Any]] = None,
        raw_input: Optional[str] = None,
        normalized_input: Optional[str] = None,
        interpreted_request: Optional[str] = None,
        intent: Optional[str] = None,
        **kwargs
    ) -> TrajectoryEvent:
        self._ensure_seeded(session_id)
        with self._lock:
            turn_id = self._turn_counters.get(session_id, 1)
            traj_key = f"{session_id}_t{turn_id}"
            self._trajectory_seq_counters[traj_key] = self._trajectory_seq_counters.get(traj_key, 0) + 1
            seq_num = self._trajectory_seq_counters[traj_key]

            eff_input = input_text or user_input
            eff_obs = dict(observation or {})
            if agent_response:
                eff_obs["agent_response"] = agent_response
            if tool_outputs:
                eff_obs["tool_outputs"] = tool_outputs
            if kwargs:
                eff_obs.update(kwargs)

            event = TrajectoryEvent(
                session_id=session_id,
                turn_id=turn_id,
                agent_key=agent_key,
                event_type=event_type,
                timestamp=utc_now(),
                input_text=eff_input,
                raw_input=raw_input,
                normalized_input=normalized_input,
                interpreted_request=interpreted_request,
                intent=intent,
                action=action or (f"Response: {agent_response[:60]}" if agent_response else event_type),
                observation=eff_obs if eff_obs else None,
                tool_name=tool_name,
                tool_arguments=tool_arguments,
                tool_result=tool_result,
                outcome=outcome or "SUCCESS"
            )
            if session_id not in self._trajectory_events:
                self._trajectory_events[session_id] = []
            self._trajectory_events[session_id].append(event)
            # Bound trajectory history
            if len(self._trajectory_events[session_id]) > 200:
                self._trajectory_events[session_id] = self._trajectory_events[session_id][-200:]

            # --- P1.8 Non-blocking Persistence Projection Hook ---
            try:
                from backend.app.persistence.service import global_trajectory_persistence
                global_trajectory_persistence.schedule_persist_event(event, sequence_number=seq_num)
            except Exception as e:
                logger.warning(f"P1.8 persistence projection dispatch error (in-memory preserved): {e}")

            return event

    def get_trajectory_events(self, session_id: str) -> List[TrajectoryEvent]:
        with self._lock:
            return list(self._trajectory_events.get(session_id, []))

    def advance_turn(self, session_id: str) -> int:
        self._ensure_seeded(session_id)
        with self._lock:
            curr = self._turn_counters.get(session_id, 0) + 1
            self._turn_counters[session_id] = curr
            return curr

    def complete_trajectory(
        self,
        session_id: str,
        trajectory_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        **kwargs
    ) -> TrajectoryEvent:
        """
        Marks a trajectory as completed, records trajectory.completed event,
        and triggers downstream P1.8 persistence and asynchronous evaluation dispatch.
        Guarantees no duplicate trajectory.completed events.
        """
        self._ensure_seeded(session_id)
        turn_id = self._turn_counters.get(session_id, 1)
        eff_traj_id = trajectory_id or f"{session_id}_t{turn_id}"

        with self._lock:
            existing_events = self._trajectory_events.get(session_id, [])
            for e in existing_events:
                if e.event_type == "trajectory.completed":
                    matched_traj = (
                        getattr(e, "trajectory_id", None)
                        or (e.observation.get("trajectory_id") if isinstance(e.observation, dict) else None)
                        or (e.action.split("Trajectory ")[1].split(" completed")[0] if e.action and "Trajectory " in e.action and " completed" in e.action else None)
                        or f"{session_id}_t{e.turn_id}"
                    )
                    if matched_traj == eff_traj_id:
                        logger.info(f"Trajectory '{eff_traj_id}' already has a completed event; returning existing.")
                        return e

        obs = dict(metadata or {})
        obs["trajectory_id"] = eff_traj_id

        event = self.record_trajectory_event(
            session_id=session_id,
            agent_key=self.get_active_agent(session_id),
            event_type="trajectory.completed",
            action=f"Trajectory {eff_traj_id} completed",
            observation=obs,
            **kwargs
        )

        # Trigger downstream asynchronous evaluation job enqueue
        try:
            from backend.app.evaluation.service import global_evaluation_service
            global_evaluation_service.enqueue_evaluation(
                trajectory_id=eff_traj_id,
                session_id=session_id,
                metadata=metadata,
            )
        except Exception as eval_err:
            logger.debug(f"Evaluation enqueue dispatch notice: {eval_err}")

        return event

    # --- Conversation History ---
    def get_conversation_history(self, session_id: str) -> List[Dict[str, str]]:
        with self._lock:
            return list(self._conversation_histories.get(session_id, []))

    def add_conversation_turn(self, session_id: str, speaker: str, role: str, message: str):
        with self._lock:
            if session_id not in self._conversation_histories:
                self._conversation_histories[session_id] = []
            self._conversation_histories[session_id].append({
                "speaker": speaker,
                "role": role,
                "message": message
            })
            if len(self._conversation_histories[session_id]) > 25:
                self._conversation_histories[session_id] = self._conversation_histories[session_id][-25:]

    def end_specialist_session(self, session_id: str, agent_key: str) -> bool:
        """Drop one specialist's working session for a conversation. True if there was one."""
        with self._lock:
            removed = self._specialist_sessions.pop((session_id, agent_key.strip().lower()), None)
            if self._active_specialist_keys.get(session_id) == agent_key.strip().lower():
                self._active_specialist_keys.pop(session_id, None)
            return removed is not None

    def reset_session(self, session_id: str):
        with self._lock:
            self._active_agents.pop(session_id, None)
            self._pending_handoffs.pop(session_id, None)
            self._active_specialist_keys.pop(session_id, None)
            self._conversation_histories.pop(session_id, None)
            self._trajectory_events.pop(session_id, None)
            self._turn_counters.pop(session_id, None)
            self._seeded_sessions.discard(session_id)
            self._owners.pop(session_id, None)
            # Remove specialist sessions matching session_id
            keys_to_remove = [k for k in self._specialist_sessions.keys() if k[0] == session_id]
            for k in keys_to_remove:
                self._specialist_sessions.pop(k, None)
            logger.info(f"🧹 [SESSION MANAGER] Session '{session_id}' state completely purged.")

global_session_manager = SessionManager()
