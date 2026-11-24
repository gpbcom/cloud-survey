"""Market report revenues: the revenue a source publishes per player, for a source publishing no share.

Revision ID: 0027
Revises: 0026
Create Date: 2026-11-04 18:00:00.000000
"""

from __future__ import annotations

# Standard Library Imports.
from logging import getLogger
from typing import Optional, Sequence, Union

# Third Party Imports.
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0027"
down_revision: Optional[str] = "0026"
branch_labels: Optional[Union[str, Sequence[str]]] = None
depends_on: Optional[Union[str, Sequence[str]]] = None


def upgrade() -> None:
    """Apply the migration."""
    logger = getLogger(__name__)
    logger.debug("Adding the revenues of the market reports.")
    op.add_column("market_reports", sa.Column("revenues", JSONB, nullable=False, server_default="[]"))
    logger.info("Market report revenues added.")


def downgrade() -> None:
    """Revert the migration."""
    logger = getLogger(__name__)
    logger.warning("Dropping the revenues of the market reports: the stored figures are lost.")
    op.drop_column("market_reports", "revenues")
    logger.info("Market report revenues dropped.")
