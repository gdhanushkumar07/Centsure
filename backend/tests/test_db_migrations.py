from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from app.auth.scope import issue_demo_token, resolve_scope_from_token, seed_demo_families
from app.db import create_db_engine, make_session_factory
from app.models import User

BACKEND_ROOT = Path(__file__).resolve().parents[1]
FAMILIES_YAML = BACKEND_ROOT.parent / "data" / "families.yaml"


def test_alembic_upgrade_creates_schema_fts_and_seeds_scopes(tmp_path: Path):
    db_file = tmp_path / "test_centsure.db"
    db_url = f"sqlite:///{db_file}"

    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    engine = create_db_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    expected = {
        "families",
        "members",
        "users",
        "documents",
        "tax_profiles",
        "pages",
        "chunks",
        "chunks_fts",
        "extracted_records",
        "extracted_fields",
        "field_reviews",
        "accounts",
        "fixed_deposits",
        "mf_holdings",
        "bank_transactions",
        "conflicts",
        "chat_sessions",
        "chat_messages",
        "retrieval_results",
        "calculation_runs",
        "citations",
        "eval_cases",
        "eval_runs",
        "eval_results",
        "llm_cache",
    }
    assert expected.issubset(tables)

    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1

    session_factory = make_session_factory(engine)
    with session_factory() as db:
        counts = seed_demo_families(db, FAMILIES_YAML)
        assert counts["families"] == 2
        assert counts["members"] == 5
        assert counts["users"] == 4
        # Second call is idempotent.
        assert seed_demo_families(db, FAMILIES_YAML)["families"] == 0

        head = db.get(User, "mehta_head")
        kamala = db.get(User, "mehta_kamala")
        assert head and kamala

        head_tok = issue_demo_token(head, "test-secret")
        head_scope = resolve_scope_from_token(head_tok["token"], "test-secret", db)
        assert head_scope is not None
        assert head_scope.family_id == "fam_mehta"
        assert head_scope.role == "head"
        assert {"mem_arjun", "mem_priya", "mem_kamala", "mem_anaya"} == set(head_scope.member_ids)

        kamala_tok = issue_demo_token(kamala, "test-secret")
        kamala_scope = resolve_scope_from_token(kamala_tok["token"], "test-secret", db)
        assert kamala_scope is not None
        assert kamala_scope.role == "member"
        assert kamala_scope.member_ids == frozenset({"mem_kamala"})

        # Tampered token rejected.
        assert resolve_scope_from_token(head_tok["token"] + "x", "test-secret", db) is None
