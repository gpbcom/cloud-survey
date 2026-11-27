"""Usage assumptions: the assumptions and billing rules the workloads are costed under, in the database.

Revision ID: 0030
Revises: 0029
Create Date: 2026-11-27 18:30:00.000000
"""

from __future__ import annotations

# Standard Library Imports.
from logging import getLogger
from typing import Optional, Sequence, Union

# Third Party Imports.
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0030"
down_revision: Optional[str] = "0029"
branch_labels: Optional[Union[str, Sequence[str]]] = None
depends_on: Optional[Union[str, Sequence[str]]] = None


def upgrade() -> None:
    """Apply the migration.

    Notes:
        The table starts empty: the first comparison writes the shipped set (`conf/prices/usage-assumptions.yaml`).
    """
    logger = getLogger(__name__)
    logger.debug("Creating the usage_assumptions table.")
    op.create_table(
        "usage_assumptions",
        sa.Column("name", sa.String(length=40), primary_key=True),
        sa.Column("defaults", JSONB(), nullable=False),
        sa.Column("stages", JSONB(), nullable=False),
        sa.Column("billing", JSONB(), nullable=False),
        sa.Column("origin", sa.String(length=12), server_default="crawler", nullable=False),
        sa.Column("edited", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    logger.info("Table usage_assumptions created.")


def downgrade() -> None:
    """Revert the migration."""
    logger = getLogger(__name__)
    logger.warning("Dropping the usage_assumptions table: the assumptions a person edited are lost.")
    op.drop_table("usage_assumptions")
    logger.info("Table usage_assumptions dropped.")
