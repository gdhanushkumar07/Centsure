from pathlib import Path

import numpy as np
from alembic import command
from alembic.config import Config

from app.auth.scope import Scope, seed_demo_families
from app.db import create_db_engine, make_session_factory
from app.ingestion.pipeline import ingest_document
from app.models import Document
from app.retrieval.fusion import RankedHit, reciprocal_rank_fusion
from app.retrieval.semantic import (
    bm25_search,
    chunk_page_text,
    escape_fts_query,
    hybrid_search,
    index_document_chunks,
)

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PDF_DIR = BACKEND_ROOT.parent / "data" / "pdfs"
FAMILIES_YAML = BACKEND_ROOT.parent / "data" / "families.yaml"


class _HashEmbedder:
    """Fast deterministic bag-of-words embedder for offline CI tests."""

    model_name = "test-hash-embedder"
    vocab = ("arjun", "kamala", "iyer", "sahyadri", "deccan", "deposit", "penalty", "rate")

    def embed(self, texts: list[str]) -> np.ndarray:
        rows = []
        for t in texts:
            low = t.lower()
            rows.append([float(low.count(tok)) for tok in self.vocab])
        return np.asarray(rows, dtype=np.float32)


def test_chunking_never_crosses_pages_and_escapes_fts():
    text = " ".join(f"w{i}" for i in range(400))
    chunks = chunk_page_text(text, target_words=180, overlap_words=30)
    assert len(chunks) == 3
    # Second chunk overlaps last 30 words of first chunk.
    assert chunks[0].split()[-30:] == chunks[1].split()[:30]
    assert escape_fts_query('FD "rate" OR NOT *?') == '"fd" OR "rate" OR "or" OR "not"'


def test_rrf_merges_two_rankings():
    a = RankedHit("c1", "d1", 1, "one", 10.0, "bm25")
    b = RankedHit("c2", "d1", 1, "two", 5.0, "bm25")
    c = RankedHit("c3", "d2", 1, "three", 0.9, "vector")
    fused = reciprocal_rank_fusion([a, b], [c, a], top_n=3)
    assert fused[0].chunk_id == "c1"  # rank 1 + rank 2 beats rank 1 alone


def test_scoped_bm25_and_vector_hybrid_isolation(tmp_path: Path):
    db_url = f"sqlite:///{tmp_path / 'sem.db'}"
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    engine = create_db_engine(db_url)
    sf = make_session_factory(engine)
    embedder = _HashEmbedder()

    with sf() as db:
        seed_demo_families(db, FAMILIES_YAML)
        for fam, mem, fname, sha in [
            ("fam_mehta", "mem_arjun", "fd_sahyadri_arjun.pdf", "s1"),
            ("fam_mehta", "mem_kamala", "fd_deccan_kamala.pdf", "s2"),
            ("fam_iyer", "mem_ramesh_iyer", "iyer_fd.pdf", "s3"),
        ]:
            doc = Document(
                family_id=fam,
                member_id=mem,
                original_name=fname,
                stored_path=str(PDF_DIR / fname),
                sha256=sha,
                doc_type="pending",
                status="uploaded",
            )
            db.add(doc)
            db.commit()
            ingest_document(db, doc, PDF_DIR / fname)
            count = index_document_chunks(db, doc, embedder=embedder)
            assert count >= 1

        mehta_head = Scope(
            "fam_mehta", "mehta_head", "head", frozenset({"mem_arjun", "mem_kamala"})
        )
        kamala = Scope("fam_mehta", "mehta_kamala", "member", frozenset({"mem_kamala"}))

        # Mehta head searching "Iyer" gets zero hits (cross-family isolation BEFORE ranking).
        assert bm25_search(db, mehta_head, "Iyer") == []
        bm, vec, fused = hybrid_search(db, mehta_head, "Deccan deposit Kamala", embedder=embedder)
        assert bm and vec and fused
        assert all("Iyer" not in h.text for h in fused)

        # Kamala searching "Arjun" gets zero hits (member scoping).
        assert bm25_search(db, kamala, "Arjun") == []
