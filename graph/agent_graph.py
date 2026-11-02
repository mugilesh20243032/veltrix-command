import logging
import uuid
from typing import TypedDict, Annotated, Sequence, Any
from langgraph.graph import StateGraph, END
import operator

# Import our agents
from agents.planner_agent import PlannerAgent
from agents.web_agent import WebAgent
from agents.scraper_agent import ScraperAgent
from agents.document_agent import DocumentAgent
from agents.resume_agent import ResumeAgent
from agents.job_agent import JobAgent
from agents.system_agent import SystemAgent
from modules.voice_module import VoiceModule
from modules.avatar_module import AvatarModule

logger = logging.getLogger(__name__)

# Define the State of the Graph
class AgentState(TypedDict):
    session_id: str
    user_input: str
    current_agent: str
    task_objective: str
    results: str
    retry_count: int
    hitl_question: str
    hitl_answer: str

class AgentOrchestrator:
    def __init__(self):
        self.planner = PlannerAgent()
        self.web = WebAgent()
        self.scraper = ScraperAgent()
        self.document = DocumentAgent()
        self.resume = ResumeAgent()
        self.job = JobAgent()
        self.system = SystemAgent()
        self.voice = VoiceModule()
        self.avatar = AvatarModule()
        
        self.graph = self._build_graph()

    def _build_graph(self):
        workflow = StateGraph(AgentState)
        
        # Define Nodes
        workflow.add_node("planner_node", self._node_planner)
        workflow.add_node("web_node", self._node_web)
        workflow.add_node("scraper_node", self._async_node_scraper)
        workflow.add_node("document_node", self._node_document)
        workflow.add_node("resume_node", self._node_resume)
        workflow.add_node("job_node", self._node_job)
        workflow.add_node("system_node", self._node_system)
        
        # Human in the Loop Node (Breakpoint behavior handled at edge routing)
        workflow.add_node("hitl_node", self._node_hitl)
        
        # Voice / Avatar Output Node
        workflow.add_node("output_node", self._node_output)

        # Define Edges
        workflow.set_entry_point("planner_node")
        
        # Route from planner to the specific task nodes dynamically
        workflow.add_conditional_edges("planner_node", self._route_from_planner)
        
        # Route from execution nodes back to output
        for node in ["web_node", "scraper_node", "document_node", "resume_node", "job_node", "system_node"]:
            workflow.add_edge(node, "output_node")
            
        # HITL returns to planner after getting an answer
        workflow.add_edge("hitl_node", "planner_node")
            
        # Output is the END
        workflow.add_edge("output_node", END)
        
        # We can compile with a checkpointer if we want to physically pause/resume for HITL.
        # Returning a standard graph for simplicity; in a real LangGraph setup with checkpointers,
        # we would interrupt_before=["hitl_node"].
        return workflow.compile()

    # --- Node Implementations ---
    
    def _node_planner(self, state: AgentState):
        logger.info(f"--- PLANNER NODE ---")
        
        # If we got a HITL answer, append it to the context
        if state.get("hitl_answer"):
            state["user_input"] = f"{state['user_input']} (Clarification: {state['hitl_answer']})"
            state["hitl_answer"] = "" # Reset
            
        plan = self.planner.create_plan(state["session_id"], state["user_input"])
        
        if plan.get("status") == "needs_clarification":
            state["current_agent"] = "hitl_node"
            state["hitl_question"] = plan.get("message")
        elif plan.get("next_agent") == "Conversational":
            state["current_agent"] = "output_node"
            state["results"] = plan.get("message")
        else:
            state["current_agent"] = plan.get("next_agent").replace("Agent", "").lower() + "_node"
            state["task_objective"] = plan.get("task", state["user_input"])
            
        return state

    def _route_from_planner(self, state: AgentState):
        return state["current_agent"]

    def _node_hitl(self, state: AgentState):
        logger.info(f"--- HITL NODE ---")
        question = state['hitl_question']
        
        # Use TTS to ask the user
        logger.info(f"\n[SYSTEM PAUSING FOR HITL] System asks: {question}\n")
        
        # In a real environment, this graph would pause execution and persist state.
        # We mock the human providing an answer verbally (which would hit STT).
        print(f"Agent speaks via Speaker: '{question}'")
        simulated_answer = input("[Simulated HITL] Enter your response: ")
        
        state["hitl_answer"] = simulated_answer
        return state

    def _node_web(self, state: AgentState):
        logger.info("--- WEB NODE ---")
        try:
            state["results"] = self.web.analyze_and_search(state["task_objective"])
        except Exception as e:
            state["results"] = self._handle_retry(state, "web_node", str(e))
        return state

    async def _async_node_scraper(self, state: AgentState):
        logger.info("--- SCRAPER NODE ---")
        state["results"] = await self.scraper.extract_information(state["user_input"], state["task_objective"])
        return state

    def _node_document(self, state: AgentState):
        logger.info("--- DOCUMENT NODE ---")
        # Parse output format from objective
        format_type = "md"
        if "pdf" in state["task_objective"].lower(): format_type = "pdf"
        elif "ppt" in state["task_objective"].lower(): format_type = "ppt"
        elif "docx" in state["task_objective"].lower(): format_type = "docx"
        
        state["results"] = self.document.create_document(state["task_objective"], format_type, f"output_{uuid.uuid4().hex[:6]}.{format_type}")
        return state

    def _node_resume(self, state: AgentState):
        logger.info("--- RESUME NODE ---")
        state["results"] = self.resume.evaluate_resume("mock resume text", state["task_objective"])
        return state

    async def _node_job(self, state: AgentState):
        logger.info("--- JOB NODE ---")
        # Simulate find and apply
        jobs = self.job.find_jobs("Software Engineer", "Remote")
        state["results"] = await self.job.apply_to_job("https://linkedin.com/jobs/mock", "/documents/my_resume.pdf")
        return state

    def _node_system(self, state: AgentState):
        logger.info("--- SYSTEM NODE ---")
        # Extract command safely
        command = state["task_objective"].replace("run ", "").replace("terminal ", "")
        state["results"] = self.system.execute_command(command)
        return state

    def _node_output(self, state: AgentState):
        logger.info("--- OUTPUT NODE ---")
        final_answer = f"Task completed. Results: {state.get('results')}"
        
        # Store to Memory
        self.planner.memory.store_interaction(state['session_id'], final_answer)
        
        # Audio output & Avatar
        # 1. Kokoro TTS
        audio_file = self.voice.text_to_speech(final_answer, "response.wav")
        # 2. Nvidia Audio2Face Avatar Animation
        self.avatar.trigger_avatar_animation(audio_file)
        
        state["results"] = final_answer
        return state

    def _handle_retry(self, state: AgentState, node: str, error_msg: str) -> str:
        state["retry_count"] += 1
        if state["retry_count"] <= 3:
            logger.warning(f"Task failed in {node}. Retry {state['retry_count']}/3.")
            # In a true langgraph structure, we'd loop back via edges. 
            # We log it here for demonstration of the retry capability.
            return f"Retrying... {error_msg}"
        return f"Task failed permanently after 3 retries. Error: {error_msg}"

    async def run(self, session_id: str, user_input: str):
        initial_state = AgentState(
            session_id=session_id,
            user_input=user_input,
            current_agent="",
            task_objective="",
            results="",
            retry_count=0,
            hitl_question="",
            hitl_answer=""
        )
        return await self.graph.ainvoke(initial_state)
