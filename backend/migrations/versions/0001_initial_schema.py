"""Initial schema matching DATABASE_DESIGN.md plus FTS5 and llm_cache.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-31
"""

from collections.abc import Sequence

from alembic import op

from app.db import Base

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Ensure models are imported before creating metadata tables.
    from app import models  # noqa: F401

    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    if bind.dialect.name == "sqlite":
        op.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts "
            "USING fts5(text, chunk_id UNINDEXED)"
        )


def downgrade() -> None:
    from app import models  # noqa: F401

    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TABLE IF EXISTS chunks_fts")
    Base.metadata.drop_all(bind=bind)
