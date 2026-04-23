"""add memory summary to chat sessions

Revision ID: 0003_chat_session_memory_summary
Revises: 0002_generation_run_agent_fields
Create Date: 2026-04-23
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003_chat_session_memory_summary"
down_revision: Union[str, None] = "0002_generation_run_agent_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("chat_sessions", sa.Column("memory_summary", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("chat_sessions", "memory_summary")
