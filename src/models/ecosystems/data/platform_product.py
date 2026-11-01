from __future__ import annotations

# Standard Library Imports.
from typing import List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class PlatformProduct(BaseModel):
    """A first-party catalogue product of a platform, with its kept taxonomy categories.

    Attributes:
        provider (CloudProvider): The provider.
        year (Optional[int]): The year it was launched, `None` when its date is not a published launch date.
        deleted (Optional[int]): The year it left the catalogue, `None` while it is offered.
        categories (List[str]): Its taxonomy categories kept.
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider.")
    year: Optional[int] = Field(default=None, ge=1950, le=2100, description="The year it was launched.")
    deleted: Optional[int] = Field(default=None, ge=1950, le=2100, description="The year it left the catalogue.")
    categories: List[str] = Field(default_factory=list, description="Its taxonomy categories kept.")
