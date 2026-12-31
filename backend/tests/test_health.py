from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _make_client(**overrides) -> TestClient:
    settings = Settings(
        _env_file=None,
        groq_api_key=overrides.get("groq_api_key", ""),
        llm_model=overrides.get("llm_model", "openai/gpt-oss-120b"),
        llm_enabled=overrides.get("llm_enabled", True),
        public_demo=overrides.get("public_demo", False),
        rules_path=overrides.get("rules_path", "rules/in/nonexistent.yaml"),
    )
    return TestClient(create_app(settings))


def test_health_returns_ok_and_required_sections():
    client = _make_client()
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert "X-Trace-Id" in response.headers

    data = response.json()
    assert data["status"] == "ok"
    assert set(data.keys()) >= {"status", "db", "rules", "llm", "public_demo"}
    assert data["db"]["engine"] == "sqlite"
    assert data["rules"]["verified"] is False
    assert data["llm"]["provider"] == "groq"
    assert data["llm"]["model"] == "openai/gpt-oss-120b"
    assert data["llm"]["streaming"] is False
    assert data["llm"]["api_key_configured"] is False
    assert data["public_demo"] is False


def test_health_does_not_leak_groq_api_key():
    fake_secret = "gsk_test_do_not_leak_12345"
    client = _make_client(groq_api_key=fake_secret, llm_model="custom-test-model")
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert fake_secret not in response.text

    data = response.json()
    assert data["llm"]["api_key_configured"] is True
    assert data["llm"]["model"] == "custom-test-model"


def test_health_preserves_incoming_trace_id():
    client = _make_client()
    response = client.get("/api/v1/health", headers={"X-Trace-Id": "trace-abc-123"})
    assert response.status_code == 200
    assert response.headers["X-Trace-Id"] == "trace-abc-123"


def test_health_reports_missing_rules_file_honestly():
    client = _make_client(rules_path="rules/in/does_not_exist.yaml")
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["rules"]["status"] == "missing"
    assert response.json()["rules"]["verified"] is False
