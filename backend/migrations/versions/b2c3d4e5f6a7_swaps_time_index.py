"""indice por block_time_ms em dex_swaps (candles sem full scan)

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
"""
from alembic import op

revision = "b2c3d4e5f6a7"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE INDEX IF NOT EXISTS ix_dex_swaps_time ON dex_swaps (block_time_ms)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_dex_swaps_time")
