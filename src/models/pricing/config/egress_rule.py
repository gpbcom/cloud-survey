from __future__ import annotations

# Standard Library Imports.
from typing import Dict, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class EgressRule(BaseModel):
    """Which stored prices of a provider are its internet egress prices.

    Attributes:
        provider (CloudProvider): The provider.
        services (List[str]): The service name patterns of its egress prices (`ILIKE`).
        attributes (Dict[str, str]): The attribute patterns they must match (`ILIKE`), by attribute.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: CloudProvider = Field(description="The provider.")
    services: List[str] = Field(min_length=1, description="The service name patterns of its egress prices.")
    attributes: Dict[str, str] = Field(default_factory=dict, description="The attribute patterns they match.")
