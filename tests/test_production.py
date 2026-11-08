import pytest
import os
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.security.sandbox import CommandSandbox, SecuritySandboxError

@pytest.fixture
def sandbox():
    return CommandSandbox()

def test_sandbox_forbidden_command_blocking(sandbox):
    with pytest.raises(SecuritySandboxError) as exc_info:
        sandbox.validate_command("rm -rf /app", autonomy_level=3)
    assert "forbidden pattern" in str(exc_info.value)

def test_sandbox_autonomy_level_enforcement(sandbox):
    with pytest.raises(SecuritySandboxError) as exc_info:
        sandbox.validate_command("ls", autonomy_level=1)
    assert "autonomy level" in str(exc_info.value)

def test_sandbox_ast_eval_blocking(sandbox):
    with pytest.raises(SecuritySandboxError) as exc_info:
        sandbox.validate_python_code("eval('import os; os.system(\"calc\")')")
    assert "Forbidden dynamic execution function" in str(exc_info.value)

def test_sandbox_path_jail_containment(sandbox):
    safe_path = os.path.join(sandbox.workspace_dir, "test.txt")
    validated = sandbox.validate_path_jail(safe_path)
    assert validated == os.path.abspath(safe_path)

    # an absolute path outside the workspace, in whichever form this OS uses ("C:\Windows" is only a filename on Linux)
    outside = "C:\\Windows\\System32\\cmd.exe" if os.name == "nt" else "/etc/passwd"
    with pytest.raises(SecuritySandboxError):
        sandbox.validate_path_jail(outside)

def test_websocket_telemetry_endpoint():
    client = TestClient(app)
    with client.websocket_connect("/ws/telemetry") as websocket:
        data = websocket.receive_json()
        assert "telemetry" in data
        assert "recent_events" in data
        assert "cpu_percent" in data["telemetry"]
