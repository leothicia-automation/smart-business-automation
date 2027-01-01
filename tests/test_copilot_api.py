from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_pipeline_shortcut_returns_sqlite():
    res = client.post(
        "/copilot/chat",
        json={"question": "Donne-moi la valeur totale du pipeline", "kind": "chat"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body.get("provider") == "sqlite"
    assert "20,300" in body.get("answer", "")


def test_history_endpoint_for_lead_4():
    res = client.get("/copilot/history/4?limit=5")
    assert res.status_code == 200
    body = res.json()
    assert body["request_id"] == 4
    assert len(body["messages"]) >= 2
