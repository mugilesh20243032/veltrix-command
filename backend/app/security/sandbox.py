import os
import ast
import logging
from typing import Dict, Any, Tuple

logger = logging.getLogger(__name__)

FORBIDDEN_PATTERNS = [
    "rm -rf", "del /s", "format c:", "shutdown", "drop database", "eval(", "exec(", "__import__",
    "mkfs", "dd if=", ":(){ :|:& };:"
]

class SecuritySandboxError(Exception):
    pass

class CommandSandbox:
    """
    Security Sandboxing Engine:
    - Autonomy permission level enforcement (0=Read-only to 4=System Repair)
    - AST validation for code execution
    - Command blocklist checking
    - Workspace path jail containment
    """
    def __init__(self, workspace_dir: str = None):
        self.workspace_dir = os.path.abspath(workspace_dir or os.environ.get("WORKSPACE_DIR") or os.path.join(os.getcwd(), "workspace"))
        if not os.path.exists(self.workspace_dir):
            os.makedirs(self.workspace_dir, exist_ok=True)

    def validate_command(self, command: str, autonomy_level: int) -> bool:
        """Validates shell/system command against blocklist and autonomy permission level."""
        if autonomy_level < 2:
            raise SecuritySandboxError(f"Agent autonomy level ({autonomy_level}) insufficient for command execution.")

        cmd_lower = command.lower()
        for pattern in FORBIDDEN_PATTERNS:
            if pattern in cmd_lower:
                logger.error(f"SECURITY VIOLATION: Command contains forbidden pattern '{pattern}'. Command rejected.")
                raise SecuritySandboxError(f"Command blocked by security sandbox: forbidden pattern '{pattern}' detected.")

        return True

    def validate_python_code(self, code: str) -> bool:
        """Parses Python code into AST to detect malicious execution."""
        try:
            tree = ast.parse(code)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Name) and node.func.id in ["eval", "exec"]:
                        raise SecuritySandboxError(f"Forbidden dynamic execution function '{node.func.id}' detected in Python code.")
            return True
        except SyntaxError as e:
            raise SecuritySandboxError(f"Syntax error in code provided for sandboxed execution: {e}")

    def validate_path_jail(self, target_path: str, workspace: str = None) -> str:
        """Ensures file access stays inside the workspace (the given one, e.g. a user's own folder, else the shared one).
        Symlinks are resolved, and containment is checked by path components, so a sibling such as '<workspace>_evil'
        or a '../' escape is rejected."""
        base = os.path.realpath(workspace or self.workspace_dir)
        candidate = target_path if os.path.isabs(target_path) else os.path.join(base, target_path)
        resolved = os.path.realpath(candidate)
        try:
            inside = os.path.commonpath([base, resolved]) == base
        except ValueError:      # different drives on Windows
            inside = False
        if not inside:
            raise SecuritySandboxError(f"Path traversal blocked: target path '{target_path}' is outside the authorized workspace jail.")
        return resolved

global_security_sandbox = CommandSandbox()
