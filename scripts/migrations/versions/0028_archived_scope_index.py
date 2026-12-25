"""Archived price scope index: the backfill's merge finds the archived rows of a snapshot's services and regions.

Revision ID: 0028
Revises: 0027
Create Date: 2026-11-25 19:10:00.000000
"""

from __future__ import annotations

# Standard Library Imports.
from logging import getLogger
from typing import Optional, Sequence, Union

# Third Party Imports.
import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: Optional[str] = "0027"
branch_labels: Optional[Union[str, Sequence[str]]] = None
depends_on: Optional[Union[str, Sequence[str]]] = None


def upgrade() -> None:
    """Apply the migration.

    Notes:
        A merged snapshot ends the archived rows of its services and regions it no longer lists (`HistoryMerge`).
        Without this index each merge scanned the whole price table (5 s per AWS region file, growing with the
        history). With it, it scans the rows of the snapshot's services and regions only (0.2 s). The index is partial (the
        closed rows, as every backfilled row is), and built concurrently, outside the transaction, so a running crawl
        keeps writing. `IF NOT EXISTS`: it may have been built by hand on a database being backfilled.
    """
    logger = getLogger(__name__)
    logger.debug("Building the service_prices archived scope index concurrently, outside the transaction.")
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_service_prices_archived_scope",
            "service_prices",
            ["provider", "service", "region", "valid_from"],
            unique=False,
            postgresql_where=sa.text("valid_to IS NOT NULL"),
            postgresql_concurrently=True,
            if_not_exists=True,
        )
    logger.info("Archived price scope index created.")


def downgrade() -> None:
    """Revert the migration."""
    logger = getLogger(__name__)
    logger.warning("Dropping the archived price scope index: the backfill merges scan the price table again.")
    with op.get_context().autocommit_block():
        op.drop_index(
            "ix_service_prices_archived_scope",
            table_name="service_prices",
            postgresql_concurrently=True,
            if_exists=True,
        )
    logger.info("Archived price scope index dropped.")
