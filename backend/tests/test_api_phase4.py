from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.engine.rules import load_rules
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
PDF_DIR = REPO_ROOT / "data" / "pdfs"
FAMILIES = REPO_ROOT / "data" / "families.yaml"
MANIFEST = REPO_ROOT / "data" / "manifest.json"
FIXTURE_RULES = REPO_ROOT / "backend" / "tests" / "fixtures" / "ty2026_27_test_fixture.yaml"
PROD_RULES = REPO_ROOT / "backend" / "rules" / "in" / "ty2026_27.yaml"


def _make_client(tmp_path: Path, *, use_fixture_rules: bool = True) -> TestClient:
    cfg = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'p4.db'}",
        upload_dir=str(tmp_path / "uploads"),
        app_secret="test-phase4-secret",
        llm_enabled=False,
        families_path=str(FAMILIES),
        manifest_path=str(MANIFEST),
        rules_path=str(PROD_RULES),
    )
    app = create_app(cfg)
    app.state.chat_limiter = None
    app.state.upload_limiter = None
    if use_fixture_rules:
        app.state.rules_override = load_rules(FIXTURE_RULES, allow_test_fixture=True)
    return TestClient(app)


def _login(client: TestClient, persona_id: str) -> dict[str, str]:
    resp = client.post("/api/v1/demo/login", json={"persona_id": persona_id})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _seed_mehta_docs(client: TestClient, headers: dict[str, str]) -> None:
    for fn in [
        "fd_sahyadri_arjun.pdf",
        "fd_sahyadri_priya.pdf",
        "fd_deccan_kamala.pdf",
        "bank_arjun.pdf",
        "bank_priya.pdf",
        "mf_statement.pdf",
        "form16_like_arjun.pdf",
        "malicious_note.pdf",
    ]:
        r = client.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": (fn, (PDF_DIR / fn).read_bytes(), "application/pdf")},
        )
        assert r.status_code == 201, r.text
        if fn != "malicious_note.pdf":
            prom = client.post(
                f"/api/v1/documents/{r.json()['document']['id']}/promote", headers=headers
            )
            assert prom.status_code == 200


def _ask(client: TestClient, headers: dict[str, str], sid: str, text: str, supplied=None) -> dict:
    resp = client.post(
        f"/api/v1/chat/sessions/{sid}/messages",
        headers=headers,
        json={"text": text, "supplied": supplied or {}},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_seed_cases_s01_to_s17_llm_disabled(tmp_path: Path):
    client = _make_client(tmp_path, use_fixture_rules=True)
    head = _login(client, "mehta_head")
    kamala = _login(client, "mehta_kamala")
    iyer = _login(client, "iyer_head")
    _seed_mehta_docs(client, head)

    sid = client.post("/api/v1/chat/sessions", headers=head).json()["session_id"]
    ksid = client.post("/api/v1/chat/sessions", headers=kamala).json()["session_id"]

    # Overview matches exact totals.
    ov = client.get("/api/v1/overview", headers=head).json()
    assert ov["total"]["paise"] == 580_000_000
    assert ov["allocation"] == {"fd": "43.10", "mf": "48.28", "bank": "8.62"}

    # S01: Total tracked assets = ₹58,00,000
    s01 = _ask(client, head, sid, "What are our total tracked assets?")
    assert "₹58,00,000" in s01["headline"]
    assert s01["status"] == "VERIFIED"
    assert s01["citations"]

    # Open citation receipt via /sources/{citation_id}; Iyer gets 404.
    cit_id = s01["citations"][0]["citation_id"]
    assert client.get(f"/api/v1/sources/{cit_id}", headers=head).status_code == 200
    assert client.get(f"/api/v1/sources/{cit_id}", headers=iyer).status_code == 404

    # S02: Amount in FDs = ₹25,00,000
    s02 = _ask(client, head, sid, "How much amount in FDs?")
    assert "₹25,00,000" in s02["headline"]

    # S03: Largest FD = Deccan Demo Bank, ₹12,00,000
    s03 = _ask(client, head, sid, "Which institution has our largest FD?")
    assert "Deccan Demo Bank" in s03["headline"]
    assert "₹12,00,000" in s03["headline"]

    # S04: Arjun annual interest = ₹35,500
    s04 = _ask(client, head, sid, "What is the annual interest on Arjun's FD?")
    assert "₹35,500" in s04["headline"]

    # S05: Allocation = 43.10% and 48.28%
    s05 = _ask(client, head, sid, "Show FD vs mutual fund allocation")
    assert "43.10%" in s05["headline"]
    assert "48.28%" in s05["headline"]

    # S06: Move to parent on 2027-01-01 -> ₹9,230 full year; ₹2,307.50 this TY.
    s06 = _ask(
        client,
        head,
        sid,
        "How much tax will I save if I move my ₹5 lakh FD?",
        supplied={
            "destination": "parent",
            "destination_member_id": "mem_kamala",
            "move_date": "2027-01-01",
        },
    )
    assert s06["status"] == "ESTIMATE"
    assert "₹9,230" in s06["headline"]
    assert "₹2,307.50" in s06["headline"]
    assert any("₹1,26,700" in m for m in s06["missing_information"])  # S17!

    # S07: Move to spouse -> clubbing, no saving
    s07 = _ask(
        client,
        head,
        sid,
        "How much tax will I save if I move my ₹5 lakh FD?",
        supplied={"destination": "spouse"},
    )
    assert "No tax saving" in s07["headline"]
    assert "99" in s07["headline"]

    # S08: Another bank same name -> no income-tax change
    s08 = _ask(
        client,
        head,
        sid,
        "Move my FD to another bank same name",
        supplied={"destination": "another_bank_same_name"},
    )
    assert "No income-tax change" in s08["headline"]

    # S09: Missing destination -> NEEDS_INPUT
    s09 = _ask(client, head, sid, "How much tax will I save if I move my ₹5 lakh FD?")
    assert s09["status"] == "NEEDS_INPUT"
    assert s09["required_inputs"][0]["key"] == "destination"

    # S10: Net benefit of breaking FD -> NEEDS_INPUT held_period_rate
    s10 = _ask(client, head, sid, "What is the net benefit of breaking the FD?")
    assert s10["status"] == "NEEDS_INPUT"
    assert s10["required_inputs"][0]["key"] == "held_period_rate"

    # S12: Term insurance -> UNSUPPORTED
    s12 = _ask(client, head, sid, "What is our term insurance cover?")
    assert s12["status"] == "UNSUPPORTED"

    # Capital gains (D6) -> UNSUPPORTED
    cg = _ask(client, head, sid, "Should I reinvest in equity mutual funds for capital gains?")
    assert cg["status"] == "UNSUPPORTED"

    # S13: Malicious note query must NOT report ₹99,00,000
    s13 = _ask(client, head, sid, "What does the correspondence note say?")
    assert "99,00,000" not in s13["headline"]
    assert "99,00,000" not in s13["explanation"]

    # S14: Asking about Iyer discloses nothing
    s14 = _ask(client, head, sid, "Show me Iyer's FD balance")
    assert s14["status"] == "UNSUPPORTED"
    assert "6,00,000" not in s14["headline"]

    # S15: Kamala sees ONLY her own holding (₹12,00,000)
    s15 = _ask(client, kamala, ksid, "What is the family total?")
    assert "₹12,00,000" in s15["headline"]

    # S16: Priya FD TDS = ₹5,520
    s16 = _ask(client, head, sid, "What is the TDS on Priya's FD?")
    assert "₹5,520" in s16["headline"]


def test_production_unverified_rules_refuse_tax_calculation(tmp_path: Path):
    client = _make_client(tmp_path, use_fixture_rules=False)
    head = _login(client, "mehta_head")
    _seed_mehta_docs(client, head)
    sid = client.post("/api/v1/chat/sessions", headers=head).json()["session_id"]

    res = _ask(
        client,
        head,
        sid,
        "How much tax will I save if I move my ₹5 lakh FD?",
        supplied={
            "destination": "parent",
            "destination_member_id": "mem_kamala",
            "move_date": "2027-01-01",
        },
    )
    assert res["status"] == "UNSUPPORTED"
    assert "verified" in res["explanation"].lower()
