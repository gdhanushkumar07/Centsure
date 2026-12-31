from pathlib import Path

from alembic import command
from alembic.config import Config

from app.auth.scope import issue_demo_token, resolve_scope_from_token, seed_demo_families
from app.db import create_db_engine, make_session_factory
from app.ingestion.pipeline import ingest_document
from app.ingestion.promote import promote_document
from app.models import Chunk, Document, User
from app.retrieval import repository as repo

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PDF_DIR = BACKEND_ROOT.parent / "data" / "pdfs"
FAMILIES_YAML = BACKEND_ROOT.parent / "data" / "families.yaml"


def test_repository_enforces_family_and_member_isolation(tmp_path: Path):
    db_url = f"sqlite:///{tmp_path / 'iso.db'}"
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    engine = create_db_engine(db_url)
    sf = make_session_factory(engine)
    with sf() as db:
        seed_demo_families(db, FAMILIES_YAML)

        for fam_id, filename, sha in [
            ("fam_mehta", "fd_sahyadri_arjun.pdf", "m1"),
            ("fam_mehta", "fd_deccan_kamala.pdf", "m2"),
            ("fam_iyer", "iyer_fd.pdf", "i1"),
        ]:
            doc = Document(
                family_id=fam_id,
                original_name=filename,
                stored_path=str(PDF_DIR / filename),
                sha256=sha,
                doc_type="pending",
                status="uploaded",
            )
            db.add(doc)
            db.commit()
            ingest_document(db, doc, PDF_DIR / filename)
            promote_document(db, doc)
            mem_for_chunk = (
                "mem_arjun"
                if sha == "m1"
                else ("mem_kamala" if sha == "m2" else "mem_ramesh_iyer")
            )
            db.add(
                Chunk(
                    id=f"chunk_{sha}",
                    family_id=fam_id,
                    member_id=mem_for_chunk,
                    document_id=doc.id,
                    page_no=1,
                    ordinal=0,
                    text=f"Sample chunk for {filename}",
                )
            )
            db.commit()

        mehta_head = resolve_scope_from_token(
            issue_demo_token(db.get(User, "mehta_head"), "s")["token"], "s", db
        )
        mehta_kamala = resolve_scope_from_token(
            issue_demo_token(db.get(User, "mehta_kamala"), "s")["token"], "s", db
        )
        iyer_head = resolve_scope_from_token(
            issue_demo_token(db.get(User, "iyer_head"), "s")["token"], "s", db
        )
        assert mehta_head and mehta_kamala and iyer_head

        # Head sees Mehta FDs only (never Iyer).
        assert {fd.member_id for fd in repo.list_fixed_deposits(db, mehta_head)} == {
            "mem_arjun",
            "mem_kamala",
        }
        assert {c.id for c in repo.list_scoped_chunks(db, mehta_head)} == {"chunk_m1", "chunk_m2"}
        assert repo.get_chunk(db, mehta_head, "chunk_i1") is None

        # Kamala sees ONLY her own FD and chunk.
        assert {fd.member_id for fd in repo.list_fixed_deposits(db, mehta_kamala)} == {"mem_kamala"}
        assert {c.id for c in repo.list_scoped_chunks(db, mehta_kamala)} == {"chunk_m2"}
        assert repo.get_chunk(db, mehta_kamala, "chunk_m1") is None
        assert repo.get_member(db, mehta_kamala, "mem_arjun") is None

        # Iyer sees ONLY Iyer's FD and chunk.
        assert {fd.member_id for fd in repo.list_fixed_deposits(db, iyer_head)} == {
            "mem_ramesh_iyer"
        }
        assert {c.id for c in repo.list_scoped_chunks(db, iyer_head)} == {"chunk_i1"}
        assert repo.get_chunk(db, iyer_head, "chunk_m1") is None
