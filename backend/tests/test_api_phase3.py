from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
PDF_DIR = REPO_ROOT / "data" / "pdfs"
FAMILIES = REPO_ROOT / "data" / "families.yaml"
MANIFEST = REPO_ROOT / "data" / "manifest.json"


def _make_client(tmp_path: Path, *, public_demo: bool = False) -> TestClient:
    cfg = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_path / 'api.db'}",
        upload_dir=str(tmp_path / "uploads"),
        app_secret="test-phase3-secret",
        public_demo=public_demo,
        families_path=str(FAMILIES),
        manifest_path=str(MANIFEST),
        rules_path=str(REPO_ROOT / "backend" / "rules" / "in" / "ty2026_27.yaml"),
    )
    return TestClient(create_app(cfg))


def _auth(client: TestClient, persona_id: str) -> dict[str, str]:
    resp = client.post("/api/v1/demo/login", json={"persona_id": persona_id})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def _upload(client: TestClient, headers: dict[str, str], filename: str):
    pdf_bytes = (PDF_DIR / filename).read_bytes()
    return client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": (filename, pdf_bytes, "application/pdf")},
    )


def test_full_phase3_ingestion_review_conflict_isolation_flow(tmp_path: Path):
    client = _make_client(tmp_path)

    # Health shows live SQLite ok and unverified rules.
    h = client.get("/api/v1/health").json()
    assert h["status"] == "ok"
    assert h["db"]["status"] == "ok"
    assert h["db"]["foreign_keys"] is True
    assert h["rules"]["verified"] is False

    # Unauthenticated access rejected.
    assert client.get("/api/v1/records").status_code == 401

    mehta_head = _auth(client, "mehta_head")
    mehta_kamala = _auth(client, "mehta_kamala")
    iyer_head = _auth(client, "iyer_head")

    # 1. Upload & promote Mehta documents (all clean).
    uploaded_ids = {}
    for fn in [
        "fd_sahyadri_arjun.pdf",
        "fd_sahyadri_priya.pdf",
        "fd_deccan_kamala.pdf",
        "bank_arjun.pdf",
        "bank_priya.pdf",
        "mf_statement.pdf",
        "form16_like_arjun.pdf",
    ]:
        r = _upload(client, mehta_head, fn)
        assert r.status_code == 201, r.text
        doc_id = r.json()["document"]["id"]
        uploaded_ids[fn] = doc_id
        prom = client.post(f"/api/v1/documents/{doc_id}/promote", headers=mehta_head)
        assert prom.status_code == 200
        assert prom.json()["status"] == "ready"

    # Duplicate upload returns 409.
    dup = _upload(client, mehta_head, "fd_sahyadri_arjun.pdf")
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "DUPLICATE_DOCUMENT"

    # Records sum to exact ₹58,00,000 for head; Kamala sees ONLY her FD3 (₹12,00,000).
    head_recs = client.get("/api/v1/records", headers=mehta_head).json()["records"]
    assert sum(row["amount_paise"] for row in head_recs) == 580_000_000

    kamala_recs = client.get("/api/v1/records", headers=mehta_kamala).json()["records"]
    assert len(kamala_recs) == 1
    assert kamala_recs[0]["amount_paise"] == 120_000_000

    # Cross-family isolation: Iyer sees zero Mehta records and gets 404 on Mehta doc/file.
    assert client.get("/api/v1/records", headers=iyer_head).json()["records"] == []
    arjun_doc_id = uploaded_ids["fd_sahyadri_arjun.pdf"]
    assert client.get(f"/api/v1/documents/{arjun_doc_id}", headers=iyer_head).status_code == 404
    assert (
        client.get(f"/api/v1/documents/{arjun_doc_id}/file", headers=iyer_head).status_code == 404
    )

    # 2. Upload investment_summary.pdf -> triggers open conflict on FD1.
    sum_resp = _upload(client, mehta_head, "investment_summary.pdf")
    assert sum_resp.status_code == 201
    assert sum_resp.json()["ingestion"]["conflicts"] == 1

    conflicts = client.get("/api/v1/conflicts?status=open", headers=mehta_head).json()["conflicts"]
    assert len(conflicts) == 1
    c = conflicts[0]
    vals = {c["side_a"]["normalized_value"], c["side_b"]["normalized_value"]}
    assert vals == {"50000000", "55000000"}

    # Iyer cannot resolve or read Mehta's conflict (404).
    assert (
        client.post(
            f"/api/v1/conflicts/{c['id']}/resolve",
            headers=iyer_head,
            json={"chosen_field_id": c["side_a"]["field_id"], "reason": "nope"},
        ).status_code
        == 404
    )

    # Resolve choosing FD receipt value (50000000). Second resolve returns 409.
    receipt_side = c["side_a"] if c["side_a"]["normalized_value"] == "50000000" else c["side_b"]
    res = client.post(
        f"/api/v1/conflicts/{c['id']}/resolve",
        headers=mehta_head,
        json={"chosen_field_id": receipt_side["field_id"], "reason": "Verified against receipt."},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "resolved"
    again = client.post(
        f"/api/v1/conflicts/{c['id']}/resolve",
        headers=mehta_head,
        json={"chosen_field_id": receipt_side["field_id"], "reason": "Duplicate resolve."},
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "ALREADY_RESOLVED"

    # 3. Upload fd_bad_rate.pdf -> flagged error, blocked, human-corrected, then promoted.
    bad_resp = _upload(client, mehta_head, "fd_bad_rate.pdf")
    assert bad_resp.status_code == 201
    bad_doc_id = bad_resp.json()["document"]["id"]
    assert bad_resp.json()["document"]["status"] == "needs_review"

    detail = client.get(f"/api/v1/documents/{bad_doc_id}", headers=mehta_head).json()
    rate_field = next(
        f for rec in detail["records"] for f in rec["fields"] if f["name"] == "rate_bps"
    )
    assert rate_field["validation_status"] == "error"

    # Reject invalid correction (still 71%).
    invalid_corr = client.post(
        f"/api/v1/fields/{rate_field['id']}/review",
        headers=mehta_head,
        json={"action": "correct", "value": "7100", "reason": "still wrong"},
    )
    assert invalid_corr.status_code == 422

    # Valid correction to 710 bps (7.10%) -> audit row recorded -> promote succeeds.
    valid_corr = client.post(
        f"/api/v1/fields/{rate_field['id']}/review",
        headers=mehta_head,
        json={"action": "correct", "value": "710", "reason": "Decimal shift typo on receipt."},
    )
    assert valid_corr.status_code == 200
    assert valid_corr.json()["field"]["validation_status"] == "corrected"
    prom_bad = client.post(f"/api/v1/documents/{bad_doc_id}/promote", headers=mehta_head)
    assert prom_bad.json()["status"] == "ready"

    # 4. Delete document removes it and its derived account.
    del_resp = client.delete(f"/api/v1/documents/{bad_doc_id}", headers=mehta_head)
    assert del_resp.status_code == 204
    assert client.get(f"/api/v1/documents/{bad_doc_id}", headers=mehta_head).status_code == 404
    after_recs = client.get("/api/v1/records", headers=mehta_head).json()["records"]
    assert all(r["masked_number"] != "XXXX-9991" for r in after_recs)


def test_public_demo_rejects_arbitrary_upload_via_api(tmp_path: Path):
    client = _make_client(tmp_path, public_demo=True)
    headers = _auth(client, "mehta_head")
    resp = client.post(
        "/api/v1/documents",
        headers=headers,
        files={"file": ("evil.pdf", b"%PDF-1.4 arbitrary unapproved content", "application/pdf")},
    )
    assert resp.status_code == 415
    assert resp.json()["error"]["code"] == "UNSUPPORTED_FILE"
