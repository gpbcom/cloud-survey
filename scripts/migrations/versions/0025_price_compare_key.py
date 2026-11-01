"""Price comparison keys: the priced item of a page price, to follow its history across sources.

Revision ID: 0025
Revises: 0024
Create Date: 2026-11-01 10:00:00.000000
"""

from __future__ import annotations

# Standard Library Imports.
from logging import getLogger
from typing import Optional, Sequence, Union

# Third Party Imports.
import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: Optional[str] = "0024"
branch_labels: Optional[Union[str, Sequence[str]]] = None
depends_on: Optional[Union[str, Sequence[str]]] = None


def upgrade() -> None:
    """Apply the migration.

    Notes:
        The key is written on the prices read from pages (live, archived or documentation), and on the current API
        prices of the providers with archived pages (to find the items with an archived history). The indexes are
        partial, so they stay small, and are built concurrently, outside the transaction, so a running crawl keeps
        writing.
    """
    logger = getLogger(__name__)
    logger.debug("Adding the service_prices compare_key column.")
    op.add_column("service_prices", sa.Column("compare_key", sa.String(length=300), nullable=True))
    logger.debug("Building the service_prices comparison indexes concurrently, outside the transaction.")
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_service_prices_compare",
            "service_prices",
            ["provider", "compare_key", "valid_from"],
            unique=False,
            postgresql_where=sa.text("compare_key IS NOT NULL AND compare_key <> ''"),
            postgresql_concurrently=True,
        )
        op.create_index(
            "ix_service_prices_uncompared",
            "service_prices",
            ["provider", "id"],
            unique=False,
            postgresql_where=sa.text(
                "compare_key IS NULL AND source_kind IN ('page', 'wayback', 'commoncrawl', 'docs', 'document')"
            ),
            postgresql_concurrently=True,
        )
        op.create_index(
            "ix_service_prices_archived",
            "service_prices",
            ["provider", "compare_key"],
            unique=False,
            postgresql_where=sa.text("compare_key <> '' AND source_kind IN ('wayback', 'commoncrawl')"),
            postgresql_concurrently=True,
        )
    logger.info("Price comparison key column and indexes created.")


def downgrade() -> None:
    """Revert the migration."""
    logger = getLogger(__name__)
    logger.warning("Dropping the service_prices compare_key column: the page prices lose their compared items.")
    with op.get_context().autocommit_block():
        op.drop_index("ix_service_prices_archived", table_name="service_prices", postgresql_concurrently=True)
        op.drop_index("ix_service_prices_uncompared", table_name="service_prices", postgresql_concurrently=True)
        op.drop_index("ix_service_prices_compare", table_name="service_prices", postgresql_concurrently=True)
    op.drop_column("service_prices", "compare_key")
    logger.info("Price comparison key column and indexes dropped.")
