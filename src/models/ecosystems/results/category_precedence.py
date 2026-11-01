from __future__ import annotations

# Standard Library Imports.
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.ecosystems.enums import Precedence


class CategoryPrecedence(BaseModel):
    """Who entered a taxonomy category first on a platform: the provider with its own products, or its partners.

    Attributes:
        provider (CloudProvider): The platform.
        category (str): The taxonomy category.
        partners (int): The partner publishers listed in it on the platform's marketplace (the provider's own
            publishers aside).
        products (int): The provider's own products in it.
        partner_year (Optional[int]): The year of the partners' earliest dated listing in it.
        platform_year (Optional[int]): The year of the provider's earliest dated product in it.
        precedence (Precedence): Who came first.
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The platform.")
    category: str = Field(min_length=1, max_length=60, description="The taxonomy category.")
    partners: int = Field(ge=0, description="The partner publishers listed in it.")
    products: int = Field(ge=0, description="The provider's own products in it.")
    partner_year: Optional[int] = Field(default=None, ge=1950, le=2100, description="The partners' first year.")
    platform_year: Optional[int] = Field(default=None, ge=1950, le=2100, description="The provider's first year.")
    precedence: Precedence = Field(description="Who came first.")
