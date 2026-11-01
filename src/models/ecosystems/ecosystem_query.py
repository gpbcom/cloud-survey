from __future__ import annotations

# Standard Library Imports.
from typing import List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import CloudProvider


class EcosystemQuery(BaseModel):
    """What an ecosystem-cooperation analysis computes.

    Attributes:
        providers (List[CloudProvider]): Only these marketplaces and platforms, every one when empty.
    """

    model_config = ConfigDict(frozen=True)

    providers: List[CloudProvider] = Field(default_factory=list, description="Only these providers.")

    @field_validator("providers", mode="before")
    def validate_providers(cls, value: JsonValue) -> JsonValue:
        """Validate the raw providers: each once, in their order.

        Args:
            value (JsonValue): The raw providers.

        Returns:
            JsonValue: The providers, each once (checked by pydantic afterwards).
        """
        if isinstance(value, list):
            unique: List[JsonValue] = [*dict.fromkeys(str(item) for item in value)]
            return unique
        return value
