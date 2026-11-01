"""Price links: the catalogue product of each priced service, kept apart from its millions of prices.

Revision ID: 0023
Revises: 0022
Create Date: 2026-10-30 19:10:00.000000
"""

from __future__ import annotations

# Standard Library Imports.
from logging import getLogger
from typing import Optional, Sequence, Union

# Third Party Imports.
import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: Optional[str] = "0022"
branch_labels: Optional[Union[str, Sequence[str]]] = None
depends_on: Optional[Union[str, Sequence[str]]] = None


def upgrade() -> None:
    """Apply the migration.

    Notes:
        The indexes of `service_prices` (millions of rows) are built concurrently, outside the transaction, so a
        running crawl keeps writing. The former links stay on the rows until the next linking of each provider,
        which moves them to `price_links` (`price-coverage`).
    """
    logger = getLogger(__name__)
    logger.debug("Creating the price_links table.")
    op.create_table(
        "price_links",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("service", sa.String(length=300), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("detail", sa.Text(), server_default="", nullable=False),
        sa.Column("product_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["product_id"], ["products.id"], name=op.f("fk_price_links_product_id_products"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_price_links")),
        sa.UniqueConstraint("provider", "service", "source_url", "detail", name="ux_price_links_key"),
    )
    op.create_index("ix_price_links_product", "price_links", ["product_id"], unique=False)
    logger.debug("Building the service_prices link indexes concurrently, outside the transaction.")
    with op.get_context().autocommit_block():
        op.create_index(
            "ix_service_prices_link",
            "service_prices",
            ["provider", "service", "source_url", sa.text("coalesce(attributes ->> 'productName', '')")],
            unique=False,
            postgresql_where=sa.text("valid_to IS NULL"),
            postgresql_concurrently=True,
        )
        op.create_index(
            "ix_service_prices_unpriced",
            "service_prices",
            ["provider", "service", "source_url", sa.text("coalesce(attributes ->> 'productName', '')")],
            unique=False,
            postgresql_where=sa.text("valid_to IS NULL AND price IS NULL"),
            postgresql_concurrently=True,
        )
        op.drop_index("ix_service_prices_product", table_name="service_prices", postgresql_concurrently=True)
        op.create_index(
            "ix_service_prices_product",
            "service_prices",
            ["product_id"],
            unique=False,
            postgresql_where=sa.text("valid_to IS NULL AND product_id IS NOT NULL"),
            postgresql_concurrently=True,
        )
    logger.info("Price links table and service_prices link indexes created.")


def downgrade() -> None:
    """Revert the migration."""
    logger = getLogger(__name__)
    logger.warning("Dropping the price_links table: the links of the priced services are lost.")
    with op.get_context().autocommit_block():
        op.drop_index("ix_service_prices_product", table_name="service_prices", postgresql_concurrently=True)
        op.create_index(
            "ix_service_prices_product",
            "service_prices",
            ["product_id"],
            unique=False,
            postgresql_where=sa.text("valid_to IS NULL"),
            postgresql_concurrently=True,
        )
        op.drop_index("ix_service_prices_unpriced", table_name="service_prices", postgresql_concurrently=True)
        op.drop_index("ix_service_prices_link", table_name="service_prices", postgresql_concurrently=True)
    op.drop_index("ix_price_links_product", table_name="price_links")
    op.drop_table("price_links")
    logger.info("Price links table dropped and the former service_prices product index restored.")
