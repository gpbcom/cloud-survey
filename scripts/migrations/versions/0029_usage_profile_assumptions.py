"""Usage profile assumptions: the usage assumptions of a profile, over those of its company stage.

Revision ID: 0029
Revises: 0028
Create Date: 2026-11-27 10:00:00.000000
"""

from __future__ import annotations

# Standard Library Imports.
from logging import getLogger
from typing import Optional, Sequence, Union

# Third Party Imports.
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0029"
down_revision: Optional[str] = "0028"
branch_labels: Optional[Union[str, Sequence[str]]] = None
depends_on: Optional[Union[str, Sequence[str]]] = None


def upgrade() -> None:
    """Apply the migration.

    Notes:
        The profiles stored keep no assumption of their own: they take those of their company stage, and their items
        keep their fixed quantities until a person gives them drivers (Prices > Usage assumptions).
    """
    logger = getLogger(__name__)
    logger.debug("Adding the assumptions column to usage_profiles.")
    op.add_column("usage_profiles", sa.Column("assumptions", JSONB(), nullable=True))
    logger.info("Usage profiles column assumptions added.")


def downgrade() -> None:
    """Revert the migration."""
    logger = getLogger(__name__)
    logger.warning("Dropping the usage_profiles assumptions column: the profiles' own assumptions are lost.")
    op.drop_column("usage_profiles", "assumptions")
    logger.info("Usage profiles column assumptions dropped.")
