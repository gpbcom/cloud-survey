"""Price link index by model and unit: the sampled prices of a linked service are found without reading the others.

Revision ID: 0026
Revises: 0025
Create Date: 2026-11-02 23:30:00.000000
"""

from __future__ import annotations

# Standard Library Imports.
from logging import getLogger
from typing import Optional, Sequence, Union

# Third Party Imports.
import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: Optional[str] = "0025"
branch_labels: Optional[Union[str, Sequence[str]]] = None
depends_on: Optional[Union[str, Sequence[str]]] = None


def upgrade() -> None:
    """Apply the migration.

    Notes:
        The Prices view samples the on-demand prices of a unit per linked service. EC2 links hold 6.7M current prices,
        89% of them reserved, savings-plan or free, which the former index made the scan read from the table before
        dropping them (seconds per draw, a minute under memory pressure). The new index is built concurrently under a
        temporary name, then replaces the former one, so a running crawl keeps writing.
    """
    logger = getLogger(__name__)
    logger.debug("Building the service_prices link index by model and unit concurrently, outside the transaction.")
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_service_prices_link_model",
            "service_prices",
            [
                "provider",
                "service",
                "source_url",
                sa.text("coalesce(attributes ->> 'productName', '')"),
                "model",
                "unit",
            ],
            unique=False,
            postgresql_where=sa.text("valid_to IS NULL"),
            postgresql_concurrently=True,
        )
        op.drop_index("ix_service_prices_link", table_name="service_prices", postgresql_concurrently=True)
    op.execute("ALTER INDEX ix_service_prices_link_model RENAME TO ix_service_prices_link")
    logger.info("Price link index rebuilt by model and unit.")


def downgrade() -> None:
    """Revert the migration."""
    logger = getLogger(__name__)
    logger.warning("Rebuilding the service_prices link index without model and unit: the Prices view slows down.")
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_service_prices_link_plain",
            "service_prices",
            ["provider", "service", "source_url", sa.text("coalesce(attributes ->> 'productName', '')")],
            unique=False,
            postgresql_where=sa.text("valid_to IS NULL"),
            postgresql_concurrently=True,
        )
        op.drop_index("ix_service_prices_link", table_name="service_prices", postgresql_concurrently=True)
    op.execute("ALTER INDEX ix_service_prices_link_plain RENAME TO ix_service_prices_link")
    logger.info("Price link index rebuilt without model and unit.")
