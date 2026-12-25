from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.enums import StorageAccess
from models.markets.exception import MarketsModelError
from models.markets.field_check import MarketFieldCheck, RawValue
from models.pricing.exception import InvalidOfferScopeError


class OfferScope(BaseModel):
    """Which offers an item may use, given the FinOps levers asked and the item's flags.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        ORDER (ClassVar[List[StorageAccess]]): The storage accesses, most frequent first.
        spot (bool): Spot capacity (lever `spot`, an interruptible item).
        commitments (bool): Reserved, savings-plan and commitment prices (lever `commitments`).
        arm (bool): ARM machines (lever `arm`).
        byol (bool): Own-licence prices (lever `byol`, the company owning its licences).
        access (StorageAccess): The least frequent access whose storage classes may serve it (lever `tiering`, a
            storage item read rarely), frequent otherwise.

    Notes:
        - The default scope is the list-price baseline:
          on demand, x86, licence included, standard storage.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()
    ORDER: ClassVar[List[StorageAccess]] = [StorageAccess.FREQUENT, StorageAccess.INFREQUENT, StorageAccess.ARCHIVE]

    model_config = ConfigDict(frozen=True, extra="forbid")

    spot: bool = Field(default=False, description="Whether spot capacity may serve it.")
    commitments: bool = Field(default=False, description="Whether committed prices may serve it.")
    arm: bool = Field(default=False, description="Whether ARM machines may serve it.")
    byol: bool = Field(default=False, description="Whether own-licence prices may serve it.")
    access: StorageAccess = Field(default=StorageAccess.FREQUENT, description="The least frequent access allowed.")

    @field_validator("spot", "commitments", "arm", "byol", mode="before")
    def validate_flags(cls, value: RawValue) -> RawValue:
        """Validate a raw flag of the scope: a flag.

        Args:
            value (RawValue): The raw flag.

        Returns:
            RawValue: The checked flag.

        Raises:
            InvalidOfferScopeError: If it is not a flag.
        """
        try:
            return cls.CHECK.flag(value, "offer scope flag")
        except MarketsModelError as e:
            raise InvalidOfferScopeError("flag", str(value), "a flag") from e

    @field_validator("access", mode="before")
    def validate_access(cls, value: RawValue) -> RawValue:
        """Validate the raw access: a `StorageAccess` value.

        Args:
            value (RawValue): The raw access.

        Returns:
            RawValue: The checked access.

        Raises:
            InvalidOfferScopeError: If it is not a `StorageAccess` value.
        """
        try:
            return cls.CHECK.choice(value, "offer scope access", [access.value for access in StorageAccess])
        except MarketsModelError as e:
            raise InvalidOfferScopeError("access", str(value), "a storage access") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def storage_classes(self) -> List[str]:
        """List the storage accesses whose classes may serve the item.

        Returns:
            List[str]: Frequent, then infrequent and archive as far as the access allows.
        """
        return [access.value for access in self.ORDER[: self.ORDER.index(self.access) + 1]]
