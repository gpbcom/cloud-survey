from __future__ import annotations

# Standard Library Imports.
from datetime import date

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field


class RevenueEdition(BaseModel):
    """An edition of the CNews ranking of the Russian IaaS providers.

    Attributes:
        url (str): The page of the ranking table.
        title (str): The title of the edition.
        published (date): When the edition was published (its year is enough to order the editions).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str = Field(pattern=r"^https?://", description="The page of the ranking table.")
    title: str = Field(min_length=1, description="The title of the edition.")
    published: date = Field(description="When the edition was published.")
