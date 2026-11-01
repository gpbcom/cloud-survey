from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from models.archive.exception import InvalidArchiveValueError
from models.cloud.enums import CloudProvider


class KeyReset(BaseModel):
    """A span when the price keys or fingerprints of a provider changed for a code reason, not a price reason.

    Attributes:
        provider (Optional[CloudProvider]): The provider, `None` for every provider.
        since (date): The first day of the span.
        until (Optional[date]): The last day of the span, the first day alone when `None`.
        reason (str): What changed in the code.

    Notes:
        The rows closed in the span are a change of key or of field, not of price: the history analyses leave them
        out. A reset waiting for its first crawl spans until that crawl, then is narrowed to its day.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: Optional[CloudProvider] = Field(default=None, description="The provider, every one when `None`.")
    since: date = Field(description="The first day of the span.")
    until: Optional[date] = Field(default=None, description="The last day of the span.")
    reason: str = Field(min_length=3, max_length=300, description="What changed in the code.")

    @field_validator("until", mode="before")
    def validate_until(cls, value: JsonValue, info: ValidationInfo) -> JsonValue:
        """Validate the raw end of the span: not before its start.

        Args:
            value (JsonValue): The raw end.
            info (ValidationInfo): The fields validated before it.

        Returns:
            JsonValue: The end (checked by pydantic afterwards).

        Raises:
            InvalidArchiveValueError: If it is before the start.
        """
        start = info.data.get("since")
        if isinstance(value, (str, date)) and isinstance(start, date) and str(value) < start.isoformat():
            raise InvalidArchiveValueError("key reset end", str(value), f"a day on or after {start.isoformat()}")
        return value

    ############################
    # Publicly Exposed Methods #
    ############################

    def covers(self, provider: CloudProvider, day: date) -> bool:
        """Tell whether a change of a provider on a day falls in the span.

        Args:
            provider (CloudProvider): The provider.
            day (date): The day of the change.

        Returns:
            bool: Whether the change is a reset, not a price change.
        """
        return (self.provider is None or self.provider is provider) and self.since <= day <= (self.until or self.since)
