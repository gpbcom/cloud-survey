from __future__ import annotations

# Third Party Imports.
from sqlalchemy import BigInteger, ForeignKey, Identity, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

# First Party Imports.
from models.storage.enums import StorageTable
from storage.tables.base import Base


class PriceLinkRow(Base):
    """The catalogue product of a priced service (see `PriceLink`).

    Attributes:
        id (Mapped[int]): The row identifier.
        provider (Mapped[str]): The cloud provider.
        service (Mapped[str]): The service, as its prices name it.
        source_url (Mapped[str]): The source of its prices.
        detail (Mapped[str]): The product detail of its prices (`productName`), empty when they have none.
        product_id (Mapped[int]): The catalogue product.

    Notes:
        One link per service, source and detail. The prices are found from a link through the expression index
        `ix_service_prices_link` of `service_prices`, and the links of a product through `ix_price_links_product`.
    """

    __tablename__ = StorageTable.PRICE_LINKS
    __table_args__ = (
        UniqueConstraint("provider", "service", "source_url", "detail", name="ux_price_links_key"),
        Index("ix_price_links_product", "product_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    provider: Mapped[str] = mapped_column(String(40))
    service: Mapped[str] = mapped_column(String(300))
    source_url: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text, server_default="")
    product_id: Mapped[int] = mapped_column(BigInteger, ForeignKey(f"{StorageTable.PRODUCTS}.id", ondelete="CASCADE"))
