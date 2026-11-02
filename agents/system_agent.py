import os
import subprocess
import logging

logger = logging.getLogger(__name__)

class SystemAgent:
    """
    Responsible for executing local commands.
    MUST strictly follow security rules: no destructive commands.
    """
    def __init__(self):
        self.forbidden_commands = ["rm -rf", "mkfs", "dd", "format", "del /s", "format c:"]

    def execute_command(self, command: str) -> str:
        """
        Evaluates safety and executes command.
        """
        logger.info(f"SystemAgent requested to run: {command}")
        
        # Security Check
        for forbidden in self.forbidden_commands:
            if forbidden in command.lower():
                logger.warning(f"Blocked destructive command: {command}")
                return "Error: Command blocked due to security rules."
                
        try:
            # Running with timeout and capturing output
            result = subprocess.run(
                command, 
                shell=True, 
                check=False, 
                capture_output=True, 
                text=True, 
                timeout=30
            )
            
            output = result.stdout
            if result.stderr:
                output += f"\nErrors:\n{result.stderr}"
                
            return output if output else "Command executed successfully (no output)."
        except subprocess.TimeoutExpired:
            return "Error: Command timed out."
        except Exception as e:
            return f"Error executing command: {str(e)}"
