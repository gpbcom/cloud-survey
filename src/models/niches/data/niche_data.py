from __future__ import annotations

# Standard Library Imports.
from typing import List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.niches.data.niche_product import NicheProduct


class NicheData(BaseModel):
    """What the niche-dynamics analysis reads from the database.

    Attributes:
        products (List[NicheProduct]): Every catalogue product with a kept domain, dated or not, live or deleted.
        domains (List[str]): The kept domains, the resources of the use profiles.
    """

    model_config = ConfigDict(frozen=True)

    products: List[NicheProduct] = Field(default_factory=list, description="The catalogue products.")
    domains: List[str] = Field(default_factory=list, description="The kept domains.")
