"""label version

Revision ID: a1b2c3d4e5f6
Revises: 045e9398f524
Create Date: 2026-11-05 11:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'a1b2c3d4e5f6'
down_revision = '045e9398f524'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('labels', sa.Column(
        'version', sa.String(length=16), nullable=False,
        server_default='tb_v1'))


def downgrade() -> None:
    with op.batch_alter_table('labels', schema=None) as batch_op:
        batch_op.drop_column('version')
