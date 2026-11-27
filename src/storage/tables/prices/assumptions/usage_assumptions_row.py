from __future__ import annotations

# Third Party Imports.
from pydantic import JsonValue
from sqlalchemy import Boolean, String, false
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

# First Party Imports.
from models.storage.enums import StorageTable
from storage.tables.base import Base


class UsageAssumptionsRow(Base):
    """The usage assumptions and billing rules the workloads are costed under (see `StoredAssumptionSet`).

    Attributes:
        name (Mapped[str]): The set's name (`current`, the set in force).
        defaults (Mapped[JsonValue]): The global defaults, as JSON.
        stages (Mapped[JsonValue]): The assumptions of each company stage, as JSON.
        billing (Mapped[JsonValue]): The billing rules, as JSON.
        origin (Mapped[str]): Who wrote it (`crawler` for the shipped set).
        edited (Mapped[bool]): Whether a person changed it.
    """

    __tablename__ = StorageTable.USAGE_ASSUMPTIONS

    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    defaults: Mapped[JsonValue] = mapped_column(JSONB, nullable=False)
    stages: Mapped[JsonValue] = mapped_column(JSONB, nullable=False)
    billing: Mapped[JsonValue] = mapped_column(JSONB, nullable=False)
    origin: Mapped[str] = mapped_column(String(12), server_default="crawler")
    edited: Mapped[bool] = mapped_column(Boolean, server_default=false())
