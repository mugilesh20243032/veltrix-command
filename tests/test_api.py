import pytest
from fastapi.testclient import TestClient
from backend.app.main import app

@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c

def test_system_health(client):
    response = client.get("/api/system/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "HEALTHY"

def test_system_telemetry(client):
    response = client.get("/api/system/telemetry")
    assert response.status_code == 200
    data = response.json()
    assert "cpu_percent" in data
    assert "ram_used_gb" in data

def test_agents_list(client):
    response = client.get("/api/agents")
    assert response.status_code == 200
    agents = response.json()
    assert len(agents) == 38

def test_maya_conversation_routing(client):
    response = client.post("/api/conversations", json={"message": "Connect me with Aria to research AI models."})
    assert response.status_code == 200
    data = response.json()
    assert data["speaker"] in ["Aria", "Maya"]
    assert data["routed_to"] == "aria"
