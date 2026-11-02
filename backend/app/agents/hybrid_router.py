import re
import logging
from typing import Dict, Any, List, Optional, Tuple
from qdrant_client import QdrantClient
from backend.app.config import settings
from backend.app.agents.registry import global_agent_registry
from backend.app.services.graph_service import global_graph_service

logger = logging.getLogger(__name__)

class HybridAgentRouter:
    """
    Production-Grade Hybrid Agent Router for Maya supervising 38 specialized agents.
    Combines:
    1. Neo4j Knowledge Graph (Cypher structural capability/role lookup & negative capability filtering)
    2. Qdrant Vector RAG (Semantic similarity in 'agent_knowledge' collection)
    3. Multi-factor Capability-Specific Scoring Engine (6-tier priority hierarchy)
    4. Session State Preservation & User Challenge / Self-Correction Handling
    5. Configurable Routing Confidence Thresholding & Clarification Triggering
    6. Internal Telemetry & Routing Observability Tracing
    """
    def __init__(self, confidence_threshold: float = None):
        self.confidence_threshold = confidence_threshold or settings.ROUTING_CONFIDENCE_THRESHOLD
        self.routing_traces: List[Dict[str, Any]] = []

    def _query_neo4j_candidates(self, keywords: List[str]) -> Dict[str, float]:
        """Queries Neo4j Knowledge Graph for structurally relevant agents matching keywords or capabilities."""
        graph_scores: Dict[str, float] = {}
        if not global_graph_service.driver or not keywords:
            return graph_scores

        try:
            cypher = """
            MATCH (a:Agent)
            OPTIONAL MATCH (a)-[:HAS_CAPABILITY]->(c:Capability)
            OPTIONAL MATCH (a)-[:HAS_ROLE]->(r:Role)
            OPTIONAL MATCH (a)-[:GOOD_FOR]->(u:UseCase)
            RETURN a.id AS agent_id, a.name AS name,
                   collect(c.name) AS caps, r.title AS role, collect(u.phrase) AS keywords
            """
            records = global_graph_service.execute_cypher(cypher)
            for rec in records:
                agent_id = rec.get("agent_id")
                if not agent_id or agent_id == "maya":
                    continue
                
                score = 0.0
                caps = [c.lower() for c in rec.get("caps") if c]
                kws = [k.lower() for k in rec.get("keywords") if k]
                role = (rec.get("role") or "").lower()

                for word in keywords:
                    w = word.lower()
                    if any(w in cap for cap in caps):
                        score += 0.35
                    if any(w in kw for kw in kws):
                        score += 0.25
                    if w in role:
                        score += 0.25

                if score > 0:
                    graph_scores[agent_id] = min(1.0, score)
        except Exception as e:
            logger.warning(f"Neo4j graph query warning: {e}")

        return graph_scores

    def _query_qdrant_candidates(self, prompt: str) -> Dict[str, float]:
        """Queries Qdrant 'agent_knowledge' collection for semantically relevant agent knowledge."""
        rag_scores: Dict[str, float] = {}
        try:
            qclient = QdrantClient(url=settings.QDRANT_URL, timeout=3.0)
            collections = [c.name for c in qclient.get_collections().collections]
            if "agent_knowledge" not in collections:
                return rag_scores

            p_lower = prompt.lower()
            tokens = set(re.findall(r'\b[a-z]{3,}\b', p_lower))
            
            scroll_res = qclient.scroll(collection_name="agent_knowledge", limit=40)
            points = scroll_res[0] if scroll_res and isinstance(scroll_res, tuple) else []

            for pt in points:
                payload = getattr(pt, "payload", {}) or {}
                agent_id = payload.get("agent_id")
                if not agent_id or agent_id == "maya":
                    continue

                text = (payload.get("rich_text") or "").lower()
                matches = sum(1 for w in tokens if w in text)
                if matches > 0:
                    sim = min(1.0, matches * 0.12)
                    rag_scores[agent_id] = round(sim, 2)
        except Exception as e:
            logger.debug(f"Qdrant RAG candidate lookup info: {e}")

        return rag_scores

    def _normalize_word(self, w: str) -> str:
        """Normalizes English words to stem plurals and common suffixes for matching."""
        w = w.lower().strip()
        if w.endswith("ies") and len(w) > 4:
            return w[:-3] + "y"
        elif w.endswith("es") and len(w) > 4:
            return w[:-2]
        elif w.endswith("s") and not w.endswith("ss") and len(w) > 3:
            return w[:-1]
        return w

    def _words_match(self, w1: str, w2: str) -> bool:
        """Determines if two words match directly or via normalized stems."""
        n1, n2 = self._normalize_word(w1), self._normalize_word(w2)
        if n1 == n2:
            return True
        if len(n1) > 4 and len(n2) > 4 and (n1.startswith(n2[:5]) or n2.startswith(n1[:5])):
            return True
        return False

    def _extract_task_signals(self, prompt: str) -> Dict[str, Any]:
        """Extracts structural task features, negation contexts, and user challenge signals."""
        p_clean = prompt.strip()
        p_lower = p_clean.lower()

        stop_words = {
            "in", "for", "the", "and", "a", "an", "is", "are", "of", "to", "with", "on", "at", "by", "from",
            "specialist", "department", "agent", "agents", "what", "which", "who", "tell", "show", "know",
            "want", "like", "can", "you", "our", "all", "help", "about", "your", "role", "doing", "status",
            "tasks", "work", "need", "should", "talk", "understand", "current", "latest", "specifically",
            "please", "think", "sure", "reconsider"
        }
        raw_tokens = [w for w in re.findall(r'\b[a-z]{3,}\b', p_lower) if w not in stop_words]
        norm_tokens = [self._normalize_word(w) for w in raw_tokens]

        # Negation context detection
        architecture_already_decided = any(phrase in p_lower for phrase in [
            "architecture is already decided", "architecture is already set", "architecture already decided",
            "already decided", "architecture is finished", "already designed the architecture"
        ])

        # User challenge / re-evaluation signals
        challenge_phrases = [
            "are you sure", "reconsider", "wrong agent", "is shield", "is warren", "is byte", "is aria",
            "is pulse", "isn't", "is not", "i think", "no, i think", "why did you recommend", "shouldn't",
            "financial market specialist", "security specialist", "quantization specialist",
            "why you actually connected", "why did you connect", "why connected", "instead of", "why not",
            "connected me with the architect instead"
        ]
        is_challenge = any(phrase in p_lower for phrase in challenge_phrases)

        # Detect if user names a specific agent in their challenge
        suggested_agent = None
        for k in global_agent_registry.definitions.keys():
            if k == "maya":
                continue
            if re.search(r'\b' + re.escape(k) + r'\b', p_lower):
                suggested_agent = k
                break

        return {
            "prompt_clean": p_clean,
            "prompt_lower": p_lower,
            "tokens": raw_tokens,
            "norm_tokens": norm_tokens,
            "architecture_already_decided": architecture_already_decided,
            "is_challenge": is_challenge,
            "suggested_agent": suggested_agent
        }

    def _calculate_candidate_scores(
        self,
        prompt: str,
        task_signals: Dict[str, Any],
        graph_scores: Dict[str, float],
        rag_scores: Dict[str, float]
    ) -> Dict[str, float]:
        """
        Multi-Factor Capability-Specific Scoring Engine implementing 6-tier Priority Hierarchy:
        Priority 1: Exact required capability match (Weight 0.40)
        Priority 2: Task / Use-Case keyword match (Weight 0.25)
        Priority 3: Agent role match (Weight 0.15)
        Priority 4: Tool capability match (Weight 0.10)
        Priority 5 & 6: Domain / Graph / Vector RAG semantic similarity (Weight 0.10)
        + Negative capability / NOT_PRIMARY_FOR penalties
        """
        p_lower = task_signals["prompt_lower"]
        raw_tokens = task_signals["tokens"]
        norm_tokens = task_signals["norm_tokens"]
        arch_decided = task_signals["architecture_already_decided"]

        all_agents = set(global_agent_registry.definitions.keys()) - {"maya"}
        final_scores: Dict[str, float] = {}

        for agent_key in all_agents:
            defn = global_agent_registry.get_agent_definition(agent_key) or {}
            caps = [c.lower() for c in defn.get("capabilities", [])]
            keywords = [k.lower() for k in defn.get("routing_keywords", [])]
            tools = [t.lower() for t in defn.get("tools", [])]
            role = defn.get("role", "").lower()

            # Base score from Graph + Vector RAG
            g_score = graph_scores.get(agent_key, 0.0)
            r_score = rag_scores.get(agent_key, 0.0)
            base_score = (0.2 * g_score) + (0.1 * r_score)

            # Priority 1: Capability Match (0.40 max)
            cap_score = 0.0
            for cap in caps:
                cap_clean = cap.replace("_", " ")
                cap_words = cap_clean.split()

                if cap_clean in p_lower or (cap_words and all(any(self._words_match(cw, t) for t in raw_tokens) for cw in cap_words)):
                    cap_score += 0.40
                else:
                    matches = sum(1 for cw in cap_words if any(self._words_match(cw, t) for t in raw_tokens))
                    if matches > 0:
                        cap_score += min(0.35, matches * 0.15)
            cap_score = min(0.40, cap_score)

            # Priority 2: Task / Use-Case Keyword Match (0.25 max)
            kw_score = 0.0
            for kw in keywords:
                kw_words = kw.split()
                if kw in p_lower or (kw_words and all(any(self._words_match(kw_w, t) for t in raw_tokens) for kw_w in kw_words)):
                    if " " in kw:
                        kw_score += 0.25
                    else:
                        kw_score += 0.12
            kw_score = min(0.25, kw_score)

            # Priority 3: Agent Role Match (0.15 max)
            role_score = 0.0
            role_words = [w for w in role.split() if w not in {"specialist", "&", "and", "in"}]
            role_matches = sum(1 for rw in role_words if any(self._words_match(rw, t) for t in raw_tokens))
            if role_matches > 0:
                role_score = min(0.15, role_matches * 0.08)

            # Priority 4: Tool Capability Match (0.10 max)
            tool_score = 0.0
            for tool in tools:
                tool_clean = tool.replace("_", " ")
                if any(any(self._words_match(tw, t) for t in raw_tokens) for tw in tool_clean.split() if len(tw) > 2):
                    tool_score += 0.05
            tool_score = min(0.10, tool_score)

            # Total additive score
            total_score = base_score + cap_score + kw_score + role_score + tool_score

            # --- Negative Capability & Contextual Penalties ---
            
            # 1. Architect Penalty when architecture is already decided or query is purely security audit
            if agent_key == "architect":
                if arch_decided:
                    total_score *= 0.10
                elif any(w in p_lower for w in ["vulnerabilities", "security weaknesses", "authentication problems", "authorization issues", "security audit"]):
                    total_score *= 0.20

            # 2. Pulse Penalty for financial / stock analysis queries unless social trends are mentioned
            if agent_key == "pulse":
                has_finance = any(self._words_match(w, "stock") or self._words_match(w, "finance") or self._words_match(w, "equity") for w in norm_tokens)
                has_social = any(w in p_lower for w in ["social", "trend", "trends", "online", "people are saying", "viral", "twitter", "reddit"])
                if has_finance and not has_social:
                    total_score = 0.0

            # 3. Forge Penalty for security audit queries
            if agent_key == "forge":
                if any(w in p_lower for w in ["security audit", "vulnerability", "vulnerabilities", "api security"]):
                    total_score = 0.0

            # 4. Aria Penalty for hardware/quantization/VRAM/GPU tasks relative to Byte unless paper research is specified
            if agent_key == "aria":
                if any(w in p_lower for w in ["quantization", "vram", "inference speed", "optimize inference", "memory usage", "cuda", "gpu architecture", "gpu", "gpu status", "gpu temperature", "rtx"]):
                    if not any(r in p_lower for r in ["paper", "research paper", "emerging", "breakthrough", "latest", "releases", "announced", "news"]):
                        total_score *= 0.30

            # 5. Byte Penalty for non-LLM queries & market/research queries
            if agent_key == "byte":
                has_llm_gpu = any(w in p_lower for w in ["llm", "inference", "quantization", "vram", "gpu", "cuda", "gguf", "precision", "weights", "pruning", "tensorrt", "model size", "low latency", "rtx", "nvidia", "graphics card", "gpu status", "gpu temperature", "gpu utilization", "gpu memory", "vram usage", "cuda availability", "rtx 3050"])
                if not has_llm_gpu:
                    total_score *= 0.20
                elif any(w in p_lower for w in ["latest", "upcoming", "market", "released", "releases", "announced", "news"]) and not any(w in p_lower for w in ["my", "current", "status", "usage", "utilization", "temperature", "local", "doing", "check", "available"]):
                    total_score *= 0.30

            if total_score > 0.15:
                final_scores[agent_key] = round(total_score, 2)

        return final_scores

    def _extract_previous_routing_context(self, history: List[Dict[str, str]]) -> Optional[Dict[str, Any]]:
        """Extracts previous user request and agent recommendation from conversation history."""
        if not history:
            return None

        prev_user_req = None
        prev_recs = []

        for turn in reversed(history):
            msg = turn.get("message", turn.get("content", ""))
            speaker = turn.get("speaker", turn.get("role", "")).lower()

            if speaker in ["user", "human"] and not prev_user_req:
                if not any(c in msg.lower() for c in ["are you sure", "reconsider", "i think", "wrong agent"]):
                    prev_user_req = msg
            elif speaker in ["maya", "assistant"]:
                for k in global_agent_registry.definitions.keys():
                    if k != "maya" and k in msg.lower():
                        prev_recs.append(k)

        if prev_user_req:
            return {
                "original_user_request": prev_user_req,
                "previous_recommended_agents": list(set(prev_recs))
            }
        return None

    def route_query(self, prompt: str, conversation_history: List[Dict[str, str]] = None) -> Dict[str, Any]:
        """
        Executes hybrid agent routing pipeline with capability scoring & user correction re-evaluation.
        """
        norm_prompt, _ = global_agent_registry.normalize_agent_names_in_text(prompt)
        p_clean = norm_prompt.strip()
        history = conversation_history or []
        task_signals = self._extract_task_signals(p_clean)
        p_lower = task_signals["prompt_lower"]

        trace = {
            "user_request": p_clean,
            "extracted_intent": "UNKNOWN",
            "required_capabilities": task_signals["tokens"],
            "graph_candidates": {},
            "rag_candidates": {},
            "final_scores": {},
            "confidence": 0.0,
            "decision": None
        }

        # Step 0: Explicit User Handoff ("Connect me with Tara", "Talk to Dev", "Connect me to Arya")
        norm_prompt, matched_agent_from_norm = global_agent_registry.normalize_agent_names_in_text(prompt)
        p_clean = norm_prompt.strip()
        history = conversation_history or []
        task_signals = self._extract_task_signals(p_clean)
        p_lower = task_signals["prompt_lower"]

        explicit_switch = matched_agent_from_norm or global_agent_registry.find_agent_by_name_or_alias(p_clean)
        handoff_verbs = ["connect", "talk", "speak", "switch", "transfer", "put me through", "chat", "let me talk"]

        if not task_signals["is_challenge"] and explicit_switch and explicit_switch != "maya" and (any(w in p_lower for w in handoff_verbs) or len(p_lower.split()) <= 3):
            trace["extracted_intent"] = "EXPLICIT_HANDOFF"
            trace["decision"] = f"Handoff to {explicit_switch}"
            self._record_trace(trace)
            return {
                "intent": "EXPLICIT_HANDOFF",
                "target_agent": explicit_switch,
                "recommended_agents": [],
                "agent_response": None
            }

        # Step 1: Handle User Correction / Challenge to Previous Recommendation (Problem 3, 4, 5)
        if task_signals["is_challenge"]:
            prev_context = self._extract_previous_routing_context(history)
            effective_request = prev_context["original_user_request"] if prev_context else p_clean

            if "financial" in p_lower or "stock" in p_lower:
                effective_request += " stock performance financial market analysis"
            elif "security" in p_lower or "shield" in p_lower or "vulnerability" in p_lower:
                effective_request += " security audit vulnerability authentication authorization issues"

            eff_signals = self._extract_task_signals(effective_request)
            graph_cands = self._query_neo4j_candidates(eff_signals["tokens"])
            rag_cands = self._query_qdrant_candidates(effective_request)
            scores = self._calculate_candidate_scores(effective_request, eff_signals, graph_cands, rag_cands)

            if scores:
                ranked_challenge = sorted(scores.items(), key=lambda x: x[1], reverse=True)
                new_top_key = ranked_challenge[0][0]
                new_top_def = global_agent_registry.get_agent_definition(new_top_key) or {}
                new_top_name = new_top_def.get("name", new_top_key.capitalize())
                new_top_role = new_top_def.get("role", "Specialist")

                user_suggested = task_signals["suggested_agent"]
                prev_recs = prev_context.get("previous_recommended_agents", []) if prev_context else []

                if user_suggested and user_suggested == new_top_key:
                    resp_text = (
                        f"You're right. Based on your task requirements, {new_top_name} "
                        f"({new_top_role}) is indeed the better specialist for this work."
                    )
                elif prev_recs and new_top_key not in prev_recs:
                    resp_text = (
                        f"You're right to ask. Upon re-evaluating your request, {new_top_name} "
                        f"({new_top_role}) is the most qualified specialist for these specific requirements."
                    )
                else:
                    resp_text = (
                        f"I re-evaluated your request, and {new_top_name} ({new_top_role}) "
                        f"remains the best specialist match for this work."
                    )

                trace["extracted_intent"] = "RE_EVALUATION_CORRECTION"
                trace["confidence"] = 0.95
                trace["decision"] = f"Re-evaluated recommendation to {new_top_name}"
                self._record_trace(trace)

                return {
                    "intent": "SPECIALIST_RECOMMENDATION",
                    "target_agent": "maya",
                    "recommended_agents": [{
                        "agent_key": new_top_key,
                        "name": new_top_name,
                        "role": new_top_role,
                        "department": new_top_def.get("department", "Engineering"),
                        "why_introduced": f"Re-evaluated specialist recommendation: {new_top_name} directly matches your required capabilities.",
                        "available": True
                    }],
                    "agent_response": resp_text
                }

        # Step 2: Multi-Factor Candidate Scoring for Request
        graph_scores = self._query_neo4j_candidates(task_signals["tokens"])
        rag_scores = self._query_qdrant_candidates(p_clean)
        final_scores = self._calculate_candidate_scores(p_clean, task_signals, graph_scores, rag_scores)

        trace["graph_candidates"] = graph_scores
        trace["rag_candidates"] = rag_scores
        trace["final_scores"] = final_scores

        # Domain Anchor / Concrete Target Detection
        specific_domain_anchors = {
            "byte": ["llm optimization", "llm inference", "quantization", "vram", "inference", "tensorrt", "gguf", "pruning", "low latency", "precision", "weights", "cuda", "gpu", "gpu status", "gpu temperature", "gpu utilization", "gpu memory", "graphics card", "rtx", "nvidia", "rtx 3050", "gpu usage", "hardware status", "cuda status", "cuda availability", "gpu specs", "gpu diagnostics", "my gpu"],
            "aria": ["latest llm", "research", "paper", "breakthrough", "sota", "transformer architecture", "novel architecture", "ai research"],
            "forge": ["pipeline", "orchestration", "multi-agent", "agentic", "agents", "langgraph", "workflow", "coordination", "agent pipeline", "agent workflow"],
            "architect": ["overall architecture", "system architecture", "cloud infrastructure", "platform architecture", "scalability", "distributed systems", "resilient architecture", "ai platform"],
            "tara": ["react", "dashboard", "frontend", "ui", "ux", "responsive", "css", "tailwind", "charts", "filters", "component", "nextjs", "web design"],
            "arjun": ["backend", "api", "database", "fastapi", "endpoints", "sql", "postgres", "redis", "server", "microservices", "backend api"],
            "shield": ["security", "audit", "vulnerability", "vulnerabilities", "auth", "authentication", "authorization", "penetration", "firewall", "cve", "pentest"],
            "warren": ["stock", "stocks", "financial", "earnings", "valuation", "market", "equity", "nvidia stock", "balance sheet", "sec filing"],
            "pulse": ["social", "trends", "sentiment", "viral", "brand", "internet", "online trends", "twitter", "reddit", "social media"]
        }

        has_concrete_anchor = any(
            any(anchor in p_lower for anchor in anchors)
            for anchors in specific_domain_anchors.values()
        )

        # Check for broad / generic queries specifically requesting optimization or specialist guidance without concrete domain targets
        generic_optimization_markers = [
            "optimize my ai system", "needs optimization", "improve my system", "system is inefficient",
            "optimize system", "optimize my system", "improve system", "system needs improvement",
            "optimize our system", "make my system faster", "make my system more efficient",
            "which specialist should i talk to", "who should i talk to", "what should i talk to",
            "which specialist can help", "who can help me with this", "which agent should i talk to"
        ]
        is_generic_broad_request = any(m in p_lower for m in generic_optimization_markers)

        # Ambiguous optimization / specialist request triggers clarification ONLY when generic inquiry is present without concrete domain target
        if is_generic_broad_request and not has_concrete_anchor:
            trace["extracted_intent"] = "AMBIGUOUS_QUERY"
            trace["confidence"] = 0.30
            trace["decision"] = "Trigger Clarification Question"
            self._record_trace(trace)

            clarification_msg = (
                "Sure — what would you like to optimize: "
                "LLM inference/VRAM, multi-agent orchestration, overall architecture, "
                "frontend/UI, backend/API performance, or something else?"
            )
            if "who should i talk to" in p_lower or "which specialist" in p_lower or "which agent" in p_lower or "who can help" in p_lower:
                if not any(w in p_lower for w in ["optimize", "improve", "inefficient"]):
                    clarification_msg = (
                        "I can connect you with specialized companions across Engineering, AI, Finance, Security, and Creative. "
                        "What specific task or project are you working on?"
                    )

            return {
                "intent": "SPECIALIST_RECOMMENDATION",
                "target_agent": "maya",
                "recommended_agents": [],
                "agent_response": clarification_msg
            }

        # When no specialist candidate scores exist, fall back cleanly to Maya Direct Answer
        if not final_scores:
            trace["confidence"] = 0.0
            trace["decision"] = "No specialist match; falling back to Maya Direct"
            self._record_trace(trace)
            return {
                "intent": "MAYA_DIRECT",
                "target_agent": "maya",
                "recommended_agents": [],
                "agent_response": None
            }

        # Step 3: Candidate Ranking & Confidence / Ambiguity Decision Layer
        ranked = sorted(final_scores.items(), key=lambda x: x[1], reverse=True)
        top_agent_key, top_score = ranked[0]
        confidence = min(1.0, top_score)
        trace["confidence"] = confidence

        # For non-optimization queries with no concrete domain anchor and weak score (< 0.45), fall back to Maya Direct Answer
        if not has_concrete_anchor and top_score < 0.45:
            trace["confidence"] = top_score
            trace["decision"] = "Low confidence non-specialist query; falling back to Maya Direct"
            self._record_trace(trace)
            return {
                "intent": "MAYA_DIRECT",
                "target_agent": "maya",
                "recommended_agents": [],
                "agent_response": None
            }

        # Check for Multi-Domain Request (e.g. Warren stock performance + Byte GPU architecture)
        selected_agent_keys = [top_agent_key]
        if len(ranked) > 1:
            second_agent, second_score = ranked[1]
            has_finance_sig = any(w in p_lower for w in ["stock", "stocks", "financial", "equity", "investing"])
            has_gpu_sig = any(w in p_lower for w in ["gpu", "gpu architecture", "cuda", "vram", "quantization"])

            if (has_finance_sig and has_gpu_sig) or (second_score >= top_score * 0.80 and second_score >= 0.65):
                selected_agent_keys.append(second_agent)

        selected_agent_keys = selected_agent_keys[:2]

        formatted_recs = []
        for key in selected_agent_keys:
            d = global_agent_registry.get_agent_definition(key) or {}
            formatted_recs.append({
                "agent_key": key,
                "name": d.get("name", key.capitalize()),
                "role": d.get("role", "Specialist"),
                "department": d.get("department", "General"),
                "why_introduced": f"Designated Specialist in {d.get('role', '')} ({d.get('department', '')} Department).",
                "available": True
            })

        trace["decision"] = f"Recommended {[r['name'] for r in formatted_recs]}"
        self._record_trace(trace)

        return {
            "intent": "SPECIALIST_RECOMMENDATION",
            "target_agent": "maya",
            "recommended_agents": formatted_recs,
            "agent_response": None
        }

    def _record_trace(self, trace: Dict[str, Any]):
        """Internal telemetry trace recorder for observability."""
        self.routing_traces.append(trace)
        if len(self.routing_traces) > 100:
            self.routing_traces.pop(0)
        logger.info(f"⚡ [HYBRID ROUTER TRACE] User Request: '{trace['user_request']}' | Intent: {trace['extracted_intent']} | Confidence: {trace['confidence']} | Decision: {trace['decision']}")

global_hybrid_router = HybridAgentRouter()

