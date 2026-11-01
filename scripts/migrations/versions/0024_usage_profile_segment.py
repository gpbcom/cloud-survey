"""Usage profile segments: the kind and size of organization a profile stands for, and the shipped ones deleted.

Revision ID: 0024
Revises: 0023
Create Date: 2026-11-01 10:00:00.000000
"""

from __future__ import annotations

# Standard Library Imports.
from logging import getLogger
from typing import Optional, Sequence, Union

# Third Party Imports.
import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: Optional[str] = "0023"
branch_labels: Optional[Union[str, Sequence[str]]] = None
depends_on: Optional[Union[str, Sequence[str]]] = None


def upgrade() -> None:
    """Apply the migration.

    Notes:
        The profiles stored keep no segment until the next start, which writes the segment of the shipped profiles
        nobody changed (`UsageProfileSeeder`).
    """
    logger = getLogger(__name__)
    logger.debug("Adding the segment, employees and deleted_at columns to usage_profiles.")
    op.add_column("usage_profiles", sa.Column("segment", sa.String(length=20), nullable=True))
    op.add_column("usage_profiles", sa.Column("employees", sa.String(length=40), server_default="", nullable=False))
    op.add_column("usage_profiles", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    logger.info("Usage profiles columns segment, employees and deleted_at added.")


def downgrade() -> None:
    """Revert the migration."""
    logger = getLogger(__name__)
    logger.warning("Dropping the usage_profiles segment columns: the shipped profiles deleted come back.")
    op.drop_column("usage_profiles", "deleted_at")
    op.drop_column("usage_profiles", "employees")
    op.drop_column("usage_profiles", "segment")
    logger.info("Usage profiles columns segment, employees and deleted_at dropped.")
