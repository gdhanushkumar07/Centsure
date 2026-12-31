from pathlib import Path

from alembic import command
from alembic.config import Config

from app.auth.scope import seed_demo_families
from app.db import create_db_engine, make_session_factory
from app.ingestion.pipeline import ingest_document
from app.ingestion.promote import promote_document
from app.models import Conflict, Document, FixedDepositRow

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PDF_DIR = BACKEND_ROOT.parent / "data" / "pdfs"
FAMILIES_YAML = BACKEND_ROOT.parent / "data" / "families.yaml"


def _make_session(tmp_path: Path):
    db_url = f"sqlite:///{tmp_path / 'ing.db'}"
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    engine = create_db_engine(db_url)
    sf = make_session_factory(engine)
    db = sf()
    seed_demo_families(db, FAMILIES_YAML)
    return db


def test_pipeline_flags_bad_rate_and_detects_fd1_conflict(tmp_path: Path):
    db = _make_session(tmp_path)
    try:
        # 1. Clean FD1 upload -> extracted -> promoted cleanly.
        doc1 = Document(
            family_id="fam_mehta",
            original_name="fd_sahyadri_arjun.pdf",
            stored_path=str(PDF_DIR / "fd_sahyadri_arjun.pdf"),
            sha256="sha1",
            doc_type="pending",
            status="uploaded",
        )
        db.add(doc1)
        db.commit()
        res1 = ingest_document(db, doc1, PDF_DIR / "fd_sahyadri_arjun.pdf")
        assert res1["status"] == "extracted"
        assert res1["conflicts"] == 0
        prom1 = promote_document(db, doc1)
        assert prom1["status"] == "ready"
        assert prom1["promoted"]["fixed_deposits"] == 1
        assert db.query(FixedDepositRow).count() == 1

        # 2. Bad-rate FD (71.00%) -> flagged needs_review and blocked from promotion.
        bad = Document(
            family_id="fam_mehta",
            original_name="fd_bad_rate.pdf",
            stored_path=str(PDF_DIR / "fd_bad_rate.pdf"),
            sha256="sha_bad",
            doc_type="pending",
            status="uploaded",
        )
        db.add(bad)
        db.commit()
        res_bad = ingest_document(db, bad, PDF_DIR / "fd_bad_rate.pdf")
        assert res_bad["status"] == "needs_review"
        prom_bad = promote_document(db, bad)
        assert prom_bad["status"] == "needs_review"
        assert any(b["name"] == "rate_bps" for b in prom_bad["blocked_fields"])

        # 3. Investment summary (FD1 INR 5,50,000) -> creates open conflict with INR 5,00,000!
        summ = Document(
            family_id="fam_mehta",
            original_name="investment_summary.pdf",
            stored_path=str(PDF_DIR / "investment_summary.pdf"),
            sha256="sha_sum",
            doc_type="pending",
            status="uploaded",
        )
        db.add(summ)
        db.commit()
        res_sum = ingest_document(db, summ, PDF_DIR / "investment_summary.pdf")
        assert res_sum["status"] == "needs_review"
        assert res_sum["conflicts"] == 1
        conflict = db.query(Conflict).one()
        assert conflict.entity_key == "sahyadri_demo_bank:fd:xxxx_4410"
        assert conflict.field_name == "principal_paise"
        assert conflict.status == "open"
    finally:
        db.close()
