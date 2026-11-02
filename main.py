import asyncio
import os
import uuid
import logging

from graph.agent_graph import AgentOrchestrator
from modules.browser_module import global_browser

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

async def run_voice_agent_system():
    logger.info("Initializing Local Voice-Controlled Automation Agent...")
    
    # Initialize UI / Browser systems
    await global_browser.initialize()
    
    # Create the orchestration graph
    orchestrator = AgentOrchestrator()
    session_id = str(uuid.uuid4())
    
    logger.info(f"System ready! Started session: {session_id}")
    logger.info("Listening for voice commands (simulated text input for testing)...")
    logger.info("Type 'exit' to quit.\n")
    
    try:
        while True:
            # In a full voice implementation, this would trigger STT on voice activity
            user_input = input("User (Voice/Text Command): ")
            
            if user_input.lower() in ['exit', 'quit']:
                break
                
            if not user_input.strip():
                continue
                
            logger.info("Processing command through LangGraph...")
            
            # Run the agent graph
            result_state = await orchestrator.run(session_id, user_input)
            
            # The final answer is synthesized via the Output Node and spoken out loud,
            # while the UI plays the avatar blendshapes. We just print the final logical state here.
            print(f"\nFinal State Reached: {result_state.get('current_agent')}")
            print(f"Result Output: {result_state.get('results')}\n")
            
    except KeyboardInterrupt:
        logger.info("\nShutting down by user request...")
    except Exception as e:
        logger.error(f"Fatal error encountered: {e}")
    finally:
        logger.info("Cleaning up resources...")
        await global_browser.close()
        logger.info("Shutdown complete.")

if __name__ == "__main__":
    # Ensure env vars are loaded, required directories exist
    os.makedirs(os.getenv("MODELS_DIR", "/models"), exist_ok=True)
    os.makedirs("/workspace", exist_ok=True)
    os.makedirs("/documents", exist_ok=True)
    os.makedirs("/downloads", exist_ok=True)
    
    # Run the main async loop
    asyncio.run(run_voice_agent_system())
