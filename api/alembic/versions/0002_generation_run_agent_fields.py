"""add generation run agent fields

Revision ID: 0002_generation_run_agent_fields
Revises: 0001_init_rag_schema
Create Date: 2026-04-23
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002_generation_run_agent_fields"
down_revision: Union[str, None] = "0001_init_rag_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("generation_runs", sa.Column("mode", sa.String(length=16), nullable=True))
    op.add_column("generation_runs", sa.Column("llm_calls", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("generation_runs", sa.Column("tool_calls", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("generation_runs", sa.Column("prompt_version", sa.String(length=64), nullable=True))
    op.alter_column("generation_runs", "llm_calls", server_default=None)
    op.alter_column("generation_runs", "tool_calls", server_default=None)


def downgrade() -> None:
    op.drop_column("generation_runs", "prompt_version")
    op.drop_column("generation_runs", "tool_calls")
    op.drop_column("generation_runs", "llm_calls")
    op.drop_column("generation_runs", "mode")
