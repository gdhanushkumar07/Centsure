from pathlib import Path

from fastapi.testclient import TestClient

from app.api.ratelimit import SlidingWindowRateLimiter
from app.config import Settings
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
FAMILIES = REPO_ROOT / "data" / "families.yaml"
MANIFEST = REPO_ROOT / "data" / "manifest.json"


def _make_client(tmp_path: Path, *, public_demo: bool = False) -> TestClient:
    cfg = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'sec.db'}",
        upload_dir=str(tmp_path / "uploads"),
        app_secret="sec-secret",
        llm_enabled=False,
        public_demo=public_demo,
        families_path=str(FAMILIES),
        manifest_path=str(MANIFEST),
        rules_path=str(REPO_ROOT / "backend" / "rules" / "in" / "ty2026_27.yaml"),
    )
    return TestClient(create_app(cfg))


def test_sliding_window_rate_limiter_unit():
    lim = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    assert lim.allow("ip1", now=0.0) is True
    assert lim.allow("ip1", now=10.0) is True
    assert lim.allow("ip1", now=20.0) is False
    assert lim.allow("ip2", now=20.0) is True
    assert lim.allow("ip1", now=61.0) is True


def test_chat_rate_limit_enforced_at_10_per_minute(tmp_path: Path):
    client = _make_client(tmp_path)
    tok = client.post("/api/v1/demo/login", json={"persona_id": "mehta_head"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    sid = client.post("/api/v1/chat/sessions", headers=h).json()["session_id"]

    statuses = [
        client.post(
            f"/api/v1/chat/sessions/{sid}/messages", headers=h, json={"text": "hello"}
        ).status_code
        for _ in range(11)
    ]
    assert statuses[:10] == [200] * 10
    assert statuses[10] == 429


def test_eval_run_endpoint_disabled_in_public_demo(tmp_path: Path):
    client = _make_client(tmp_path, public_demo=True)
    tok = client.post("/api/v1/demo/login", json={"persona_id": "mehta_head"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    resp = client.post("/api/v1/eval/runs", headers=h)
    assert resp.status_code == 404
    runs = client.get("/api/v1/eval/runs", headers=h)
    assert runs.status_code == 200
    assert runs.json()["runs"] == []
