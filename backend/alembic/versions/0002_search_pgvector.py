"""Add pgvector extension, listing embeddings, FTS, and pg_trgm indexes.

Revision ID: 0002_search_pgvector
Revises: 0001_initial_schema
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "0002_search_pgvector"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("listings", sa.Column("embedding", Vector(384), nullable=True))

    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_listings_title_en_trgm "
        "ON listings USING gin (title_en gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_listings_title_hi_trgm "
        "ON listings USING gin (title_hi gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_listings_title_ta_trgm "
        "ON listings USING gin (title_ta gin_trgm_ops)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_listings_fts_simple ON listings USING gin ("
        "to_tsvector('simple', coalesce(title_en, '') || ' ' || coalesce(title_hi, '') || ' ' || "
        "coalesce(title_ta, '') || ' ' || coalesce(description_en, '') || ' ' || "
        "coalesce(description_hi, '') || ' ' || coalesce(description_ta, ''))"
        ")"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_listings_embedding_hnsw "
        "ON listings USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_listings_embedding_hnsw")
    op.execute("DROP INDEX IF EXISTS ix_listings_fts_simple")
    op.execute("DROP INDEX IF EXISTS ix_listings_title_ta_trgm")
    op.execute("DROP INDEX IF EXISTS ix_listings_title_hi_trgm")
    op.execute("DROP INDEX IF EXISTS ix_listings_title_en_trgm")
    op.drop_column("listings", "embedding")
