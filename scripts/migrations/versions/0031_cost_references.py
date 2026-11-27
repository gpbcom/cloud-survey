"""Cost references: the reference costs of the use cases from credible public sources, in the database.

Revision ID: 0031
Revises: 0030
Create Date: 2026-11-27 20:00:00.000000
"""

from __future__ import annotations

# Standard Library Imports.
from logging import getLogger
from typing import Optional, Sequence, Union

# Third Party Imports.
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0031"
down_revision: Optional[str] = "0030"
branch_labels: Optional[Union[str, Sequence[str]]] = None
depends_on: Optional[Union[str, Sequence[str]]] = None


def upgrade() -> None:
    """Apply the migration.

    Notes:
        The table starts empty: `ReferenceImporter` writes the references collected
        (docs/analysis/simulator-credibility.md).
    """
    logger = getLogger(__name__)
    logger.debug("Creating the cost_references table.")
    op.create_table(
        "cost_references",
        sa.Column("reference_key", sa.String(length=64), primary_key=True),
        sa.Column("profile", sa.String(length=120), nullable=False),
        sa.Column("provider", sa.String(length=60), nullable=False),
        sa.Column("region", sa.String(length=80), nullable=False),
        sa.Column("monthly_usd", sa.Float(), nullable=False),
        sa.Column("currency_original", sa.String(length=3), server_default="USD", nullable=False),
        sa.Column("fx_rate_used", sa.Float(), nullable=True),
        sa.Column("method", sa.String(length=40), nullable=False),
        sa.Column("items", JSONB(), nullable=False),
        sa.Column("source_urls", JSONB(), nullable=False),
        sa.Column("retrieved", sa.Date(), nullable=False),
        sa.Column("comparability", sa.String(length=10), nullable=False),
        sa.Column("notes", sa.Text(), server_default="", nullable=False),
    )
    op.create_index("ix_cost_references_profile", "cost_references", ["profile"])
    logger.info("Table cost_references created.")


def downgrade() -> None:
    """Revert the migration."""
    logger = getLogger(__name__)
    logger.warning("Dropping the cost_references table: the reference costs are lost.")
    op.drop_index("ix_cost_references_profile", table_name="cost_references")
    op.drop_table("cost_references")
    logger.info("Table cost_references dropped.")
