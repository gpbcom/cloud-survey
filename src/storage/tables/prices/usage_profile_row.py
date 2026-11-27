from __future__ import annotations

# Standard Library Imports.
from datetime import datetime
from typing import Optional

# Third Party Imports.
from pydantic import JsonValue
from sqlalchemy import Boolean, DateTime, String, Text, false
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

# First Party Imports.
from models.storage.enums import StorageTable
from storage.tables.base import Base


class UsageProfileRow(Base):
    """A workload whose monthly cost is compared across the providers (see `UsageProfile`).

    Attributes:
        name (Mapped[str]): The name of the profile.
        description (Mapped[str]): What workload it stands for.
        segment (Mapped[Optional[str]]): The kind of organization running it (`CompanySegment`), if any.
        employees (Mapped[str]): The size of that organization, e.g. `10-50`, empty when unknown.
        items (Mapped[JsonValue]): Its consumptions per month, as JSON.
        origin (Mapped[str]): Who wrote it.
        edited (Mapped[bool]): Whether a person changed it.
        assumptions (Mapped[Optional[JsonValue]]): Its own usage assumptions, as JSON, `None` for those of its company
            stage.
        deleted_at (Mapped[Optional[datetime]]): When a person deleted it, for a shipped profile (kept so that the
            next start does not write it again), `None` while it is listed.
    """

    __tablename__ = StorageTable.USAGE_PROFILES

    name: Mapped[str] = mapped_column(String(120), primary_key=True)
    description: Mapped[str] = mapped_column(Text, server_default="")
    segment: Mapped[Optional[str]] = mapped_column(String(20))
    employees: Mapped[str] = mapped_column(String(40), server_default="")
    items: Mapped[JsonValue] = mapped_column(JSONB, nullable=False)
    origin: Mapped[str] = mapped_column(String(12), server_default="user")
    edited: Mapped[bool] = mapped_column(Boolean, server_default=false())
    assumptions: Mapped[Optional[JsonValue]] = mapped_column(JSONB)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
