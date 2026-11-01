from __future__ import annotations

# Standard Library Imports.
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.correspondence.enums import MemberRole


class PricedProduct(BaseModel):
    """A catalogue service with prices, offered in the service picker or added as an equivalent of a service picked.

    Attributes:
        id (int): The catalogue product.
        provider (CloudProvider): Its provider.
        name (str): Its name.
        concept (Optional[str]): The correspondence it was found through, `None` for a service picked.
        role (Optional[MemberRole]): How it matches that correspondence, `None` for a service picked.
        confidence (Optional[int]): The confidence of the match (0 to 100), `None` for a service picked.
        of (Optional[int]): The service picked it is an equivalent of, `None` for a service picked.
    """

    model_config = ConfigDict(frozen=True)

    id: int = Field(ge=1, description="The catalogue product.")
    provider: CloudProvider = Field(description="Its provider.")
    name: str = Field(min_length=1, max_length=500, description="Its name.")
    concept: Optional[str] = Field(default=None, max_length=300, description="The correspondence it was found through.")
    role: Optional[MemberRole] = Field(default=None, description="How it matches the correspondence.")
    confidence: Optional[int] = Field(default=None, ge=0, le=100, description="The confidence of the match.")
    of: Optional[int] = Field(default=None, ge=1, description="The service picked it is an equivalent of.")
