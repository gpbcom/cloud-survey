from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import Optional

# Third Party Imports.
from pydantic import JsonValue
from sqlalchemy import Date, Float, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

# First Party Imports.
from models.storage.enums import StorageTable
from storage.tables.base import Base


class CostReferenceRow(Base):
    """A reference cost of a use case at a provider and region, from a credible public source (see `CostReference`).

    Attributes:
        reference_key (Mapped[str]): Its identifier.
        profile (Mapped[str]): The use case (the usage profile's name).
        provider (Mapped[str]): The provider.
        region (Mapped[str]): The region priced.
        monthly_usd (Mapped[float]): The cost a month, in US dollars.
        currency_original (Mapped[str]): The currency of the source.
        fx_rate_used (Mapped[Optional[float]]): The US dollars of a unit of that currency.
        method (Mapped[str]): How it was obtained (`ReferenceMethod`).
        items (Mapped[JsonValue]): The items priced, as JSON.
        source_urls (Mapped[JsonValue]): Where it comes from, as JSON.
        retrieved (Mapped[date]): When it was read.
        comparability (Mapped[str]): How close it is to the use case (`Comparability`).
        notes (Mapped[str]): What it assumes.
    """

    __tablename__ = StorageTable.COST_REFERENCES

    reference_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    profile: Mapped[str] = mapped_column(String(120), index=True)
    provider: Mapped[str] = mapped_column(String(60))
    region: Mapped[str] = mapped_column(String(80))
    monthly_usd: Mapped[float] = mapped_column(Float)
    currency_original: Mapped[str] = mapped_column(String(3), server_default="USD")
    fx_rate_used: Mapped[Optional[float]] = mapped_column(Float)
    method: Mapped[str] = mapped_column(String(40))
    items: Mapped[JsonValue] = mapped_column(JSONB, nullable=False)
    source_urls: Mapped[JsonValue] = mapped_column(JSONB, nullable=False)
    retrieved: Mapped[date] = mapped_column(Date)
    comparability: Mapped[str] = mapped_column(String(10))
    notes: Mapped[str] = mapped_column(Text, server_default="")
