from __future__ import annotations

# Standard Library Imports.
from datetime import datetime
from typing import Optional

# Third Party Imports.
from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Identity, Index, String, false, func, text
from sqlalchemy.orm import Mapped, mapped_column

# First Party Imports.
from models.storage.enums import StorageTable
from storage.tables.base import Base
from storage.tables.prices.staging.price_columns import PriceColumns


class ServicePriceRow(PriceColumns, Base):
    """A price of a cloud service, for the time it applied (see `StoredPrice`).

    Attributes:
        id (Mapped[int]): The row identifier.
        product_id (Mapped[Optional[int]]): The catalogue product of this very price (a row link), `NULL` when
            it is that of its service (`price_links`).
        origin (Mapped[str]): Who wrote it (`crawler`, `user`).
        edited (Mapped[bool]): Whether a person changed it: a crawl never closes nor replaces it.
        valid_from (Mapped[datetime]): Since when it applies.
        valid_to (Mapped[Optional[datetime]]): Until when it applied, `NULL` while it is current.
        compare_key (Mapped[Optional[str]]): The priced item of a page price, read from its texts
            (`PriceComparator`), that follows its history across sources, `NULL` for the API prices.

    Notes:
        The current prices are the rows without `valid_to`: a partial unique index keeps one per provider and
        `sku_key`, and the indexes of the readings (by service and region, by unit and model, the workload
        candidates by typed attribute) are partial on the current rows too. The prices of a service link are
        found by `ix_service_prices_link` (provider, service, source, product detail, model and unit, so a sample
        of the on-demand prices of a unit reads no other row), the unpriced statements
        by the small `ix_service_prices_unpriced`. The backfill's merges find the archived rows of a snapshot's
        services and regions by `ix_service_prices_archived_scope`, partial on the closed rows.
    """

    __tablename__ = StorageTable.SERVICE_PRICES
    __table_args__ = (
        Index(
            "ux_service_prices_current",
            "provider",
            "sku_key",
            unique=True,
            postgresql_where=text("valid_to IS NULL"),
        ),
        Index("ix_service_prices_service", "provider", "service", "region", postgresql_where=text("valid_to IS NULL")),
        Index("ix_service_prices_unit", "unit", "model", "provider", postgresql_where=text("valid_to IS NULL")),
        Index(
            "ix_service_prices_compute",
            "family",
            "vcpu",
            "memory_gib",
            postgresql_where=text("valid_to IS NULL AND vcpu IS NOT NULL"),
        ),
        Index(
            "ix_service_prices_product",
            "product_id",
            postgresql_where=text("valid_to IS NULL AND product_id IS NOT NULL"),
        ),
        Index(
            "ix_service_prices_link",
            "provider",
            "service",
            "source_url",
            text("coalesce(attributes ->> 'productName', '')"),
            "model",
            "unit",
            postgresql_where=text("valid_to IS NULL"),
        ),
        Index(
            "ix_service_prices_unpriced",
            "provider",
            "service",
            "source_url",
            text("coalesce(attributes ->> 'productName', '')"),
            postgresql_where=text("valid_to IS NULL AND price IS NULL"),
        ),
        Index("ix_service_prices_history", "provider", "sku_key", "valid_from"),
        Index(
            "ix_service_prices_compare",
            "provider",
            "compare_key",
            "valid_from",
            postgresql_where=text("compare_key IS NOT NULL AND compare_key <> ''"),
        ),
        Index(
            "ix_service_prices_uncompared",
            "provider",
            "id",
            postgresql_where=text(
                "compare_key IS NULL AND source_kind IN ('page', 'wayback', 'commoncrawl', 'docs', 'document')"
            ),
        ),
        Index(
            "ix_service_prices_archived",
            "provider",
            "compare_key",
            postgresql_where=text("compare_key <> '' AND source_kind IN ('wayback', 'commoncrawl')"),
        ),
        Index(
            "ix_service_prices_archived_scope",
            "provider",
            "service",
            "region",
            "valid_from",
            postgresql_where=text("valid_to IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    product_id: Mapped[Optional[int]] = mapped_column(
        BigInteger, ForeignKey(f"{StorageTable.PRODUCTS}.id", ondelete="SET NULL")
    )
    origin: Mapped[str] = mapped_column(String(12), server_default="crawler")
    edited: Mapped[bool] = mapped_column(Boolean, server_default=false())
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    valid_to: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    compare_key: Mapped[Optional[str]] = mapped_column(String(300))
