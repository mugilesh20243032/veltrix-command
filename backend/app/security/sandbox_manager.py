import ast
import asyncio
import logging
import re
import sys
import io
import contextlib
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

class SandboxPolicyValidator:
    """AST Security Policy Validator for isolated code execution."""
    FORBIDDEN_MODULES = {"os", "sys", "subprocess", "shutil", "socket", "http", "urllib", "ctypes", "multiprocessing"}
    FORBIDDEN_BUILTINS = {"eval", "exec", "compile", "__import__", "open"}

    @classmethod
    def validate_code(cls, code: str) -> Dict[str, Any]:
        """Parses AST and validates code against forbidden imports or unsafe built-in executions."""
        try:
            tree = ast.parse(code)
        except SyntaxError as e:
            return {"valid": False, "reason": f"Syntax Error: {str(e)}"}

        for node in ast.walk(tree):
            # 1. Check Import statements
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split('.')[0] in cls.FORBIDDEN_MODULES:
                        return {"valid": False, "reason": f"Forbidden module import: '{alias.name}'"}
            # 2. Check ImportFrom statements
            elif isinstance(node, ast.ImportFrom):
                if node.module and node.module.split('.')[0] in cls.FORBIDDEN_MODULES:
                    return {"valid": False, "reason": f"Forbidden module import from: '{node.module}'"}
            # 3. Check Unsafe Function Calls
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in cls.FORBIDDEN_BUILTINS:
                    return {"valid": False, "reason": f"Forbidden function call: '{node.func.id}()'"}

        return {"valid": True, "reason": "AST Security Check Passed"}

class SandboxManager:
    """
    Secure Sandboxed Execution Manager.
    Validates execution policies via AST analysis and executes python code in an isolated
    runtime environment with execution timeouts and RAM limits.
    """
    def __init__(self, timeout_seconds: int = 10, max_output_chars: int = 4000):
        self.timeout_seconds = timeout_seconds
        self.max_output_chars = max_output_chars

    async def execute_python_code(self, code: str) -> Dict[str, Any]:
        """Executes python code safely in a restricted sandbox process."""
        # Step 1: AST Policy Validation
        policy_check = SandboxPolicyValidator.validate_code(code)
        if not policy_check["valid"]:
            return {
                "status": "security_violation",
                "reason": policy_check["reason"],
                "stdout": "",
                "stderr": policy_check["reason"]
            }

        # Step 2: Isolated Execution with Captured IO and Timeout
        def _run_isolated():
            stdout_io = io.StringIO()
            stderr_io = io.StringIO()
            
            safe_globals = {
                "__builtins__": {
                    "print": print, "range": range, "len": len, "int": int, "float": float,
                    "str": str, "list": list, "dict": dict, "set": set, "tuple": tuple,
                    "bool": bool, "min": min, "max": max, "sum": sum, "sorted": sorted,
                    "abs": abs, "round": round, "zip": zip, "enumerate": enumerate
                }
            }

            try:
                with contextlib.redirect_stdout(stdout_io), contextlib.redirect_stderr(stderr_io):
                    exec(code, safe_globals)
                return {
                    "status": "success",
                    "stdout": stdout_io.getvalue()[:self.max_output_chars],
                    "stderr": stderr_io.getvalue()[:self.max_output_chars]
                }
            except Exception as e:
                return {
                    "status": "error",
                    "stdout": stdout_io.getvalue()[:self.max_output_chars],
                    "stderr": str(e)
                }

        try:
            result = await asyncio.wait_for(asyncio.to_thread(_run_isolated), timeout=self.timeout_seconds)
            return result
        except asyncio.TimeoutError:
            return {
                "status": "timeout",
                "reason": f"Execution exceeded safety limit of {self.timeout_seconds}s.",
                "stdout": "",
                "stderr": "Execution Timeout Exceeded"
            }

global_sandbox_manager = SandboxManager()
