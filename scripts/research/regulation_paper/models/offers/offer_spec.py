from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import ClassVar, Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.enums import CloudProvider, RateRule
from scripts.research.regulation_paper.models.exception import InvalidOfferSpecError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck
from scripts.research.regulation_paper.models.offers.free_allowance import FreeAllowance


class OfferSpec(BaseModel):
    """Which stored price rows are one provider's offer (its internet egress, its standard object storage).

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        provider (str): The provider.
        label (str): What the offer is, as the charts name it.
        regions (List[str]): The regions read, every one when empty.
        families (List[str]): The price families read, every one when empty.
        services (List[str]): The services read, every one when empty.
        match (Dict[str, str]): For a column (`sku_key`, `service`, `family`, `region`) or an attribute, a regular
            expression its value must contain (case ignored).
        rate (RateRule): How the prices of one tier are combined when several rows give it.
        free (List[FreeAllowance]): The free monthly volumes granted outside the price list, by date.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    provider: str = Field(description="The provider.", examples=["amazon-web-services"])
    label: str = Field(min_length=1, description="What the offer is.", examples=["EC2 egress to the internet, Ireland"])
    regions: List[str] = Field(default_factory=list, description="The regions read.", examples=[["eu-west-1"]])
    families: List[str] = Field(default_factory=list, description="The families read.", examples=[["Data Transfer"]])
    services: List[str] = Field(default_factory=list, description="The services read.", examples=[["AmazonS3"]])
    match: Dict[str, str] = Field(
        default_factory=dict,
        description="The pattern each column or attribute must contain.",
        examples=[{"usageType": "^EU-DataTransfer-Out-Bytes$"}],
    )
    rate: RateRule = Field(default=RateRule.HIGHEST, description="How one tier's prices are combined.")
    free: List[FreeAllowance] = Field(default_factory=list, description="The free monthly volumes, by date.")

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> Optional[str]:
        """Validate the raw provider: a CloudProvider value.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidOfferSpecError: If it is not a CloudProvider value.
        """
        try:
            return cls.CHECK.choice(value, "provider", list(CloudProvider))
        except StudyModelError as e:
            raise InvalidOfferSpecError("provider", str(value), "a CloudProvider value") from e

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> Optional[str]:
        """Validate the raw label: a text of 1 to 200 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidOfferSpecError: If it is not a text of 1 to 200 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 200)
        except StudyModelError as e:
            raise InvalidOfferSpecError("label", str(value), "a text of 1 to 200 characters") from e

    @field_validator("regions", "families", "services", mode="before")
    def validate_filters(cls, value: RawValue, info: ValidationInfo) -> List[str]:
        """Validate the raw regions, families and services: a list of texts of 1 to 300 characters.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            List[str]: The checked value.

        Raises:
            InvalidOfferSpecError: If it is not a list of texts of 1 to 300 characters.
        """
        try:
            return cls.CHECK.texts(value, str(info.field_name), 300)
        except StudyModelError as e:
            raise InvalidOfferSpecError(
                str(info.field_name), str(value), "a list of texts of 1 to 300 characters"
            ) from e

    @field_validator("match", mode="before")
    def validate_match(cls, value: RawValue) -> Dict[str, str]:
        """Validate the raw match: a mapping of texts of 1 to 300 characters by name.

        Args:
            value (RawValue): The raw value.

        Returns:
            Dict[str, str]: The checked value.

        Raises:
            InvalidOfferSpecError: If it is not a mapping of texts of 1 to 300 characters by name.
        """
        try:
            return cls.CHECK.labels(value, "match", 300)
        except StudyModelError as e:
            raise InvalidOfferSpecError("match", str(value), "a mapping of texts of 1 to 300 characters by name") from e

    @field_validator("rate", mode="before")
    def validate_rate(cls, value: RawValue) -> Optional[str]:
        """Validate the raw rate: a RateRule value.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidOfferSpecError: If it is not a RateRule value.
        """
        try:
            return cls.CHECK.choice(value, "rate", list(RateRule))
        except StudyModelError as e:
            raise InvalidOfferSpecError("rate", str(value), "a RateRule value") from e

    @field_validator("free", mode="before")
    def validate_free(cls, value: RawValue) -> List[JsonValue]:
        """Validate the raw free: a list of free allowances.

        Args:
            value (RawValue): The raw value.

        Returns:
            List[JsonValue]: The checked value.

        Raises:
            InvalidOfferSpecError: If it is not a list of free allowances.
        """
        try:
            return cls.CHECK.items(value, "free", "free allowances")
        except StudyModelError as e:
            raise InvalidOfferSpecError("free", str(value), "a list of free allowances") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def free_gib(self, day: date) -> float:
        """Get the free monthly volume granted outside the price list on a day.

        Args:
            day (date): The day.

        Returns:
            float: The latest allowance started by then, in GiB (0 without one).
        """
        started = [allowance for allowance in self.free if allowance.since <= day]
        return max(started, key=lambda allowance: allowance.since).gib if started else 0.0
