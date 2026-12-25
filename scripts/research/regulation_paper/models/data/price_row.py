from __future__ import annotations

# Standard Library Imports.
from datetime import date, datetime
from typing import ClassVar, Dict, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.enums import CloudProvider
from scripts.research.regulation_paper.models.exception import InvalidPriceRowError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class PriceRow(BaseModel):
    """One stored price (`service_prices`), as the checks read it.

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        provider (str): The provider's identifier, e.g. `amazon-web-services`.
        sku_key (str): The provider's key of the priced item.
        service (str): The service.
        family (str): The price family, empty when none.
        region (str): The region.
        vcpu (Optional[float]): Its virtual CPUs, if any.
        memory_gib (Optional[float]): Its memory in GiB, if any.
        os (Optional[str]): Its operating system or engine, if any.
        attributes (Dict[str, JsonValue]): The other attributes the source states.
        unit (str): The normalized unit, e.g. `gib-month`.
        unit_factor (float): The normalized units in one raw unit.
        price (float): The price of one raw unit.
        currency (Optional[str]): Its currency, US dollars when none.
        model (str): How it is charged, e.g. `on-demand`.
        term (str): Its commitment term, e.g. `none`.
        tier_start (float): The raw quantity from which the price applies.
        effective_from (Optional[date]): The day the price took effect, if the source says.
        valid_from (datetime): The day the row was read.
        valid_to (Optional[datetime]): The day a newer version replaced it, `None` while current.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    provider: str = Field(description="The provider.", examples=["amazon-web-services"])
    sku_key: str = Field(description="The priced item's key.", examples=["4AJHPB29ZPVFADXP.JRTCKXETXF.6YS6EN2CT7"])
    service: str = Field(description="The service.", examples=["AmazonS3"])
    family: str = Field(default="", description="The price family.", examples=["Storage"])
    region: str = Field(description="The region.", examples=["eu-west-1"])
    vcpu: Optional[float] = Field(default=None, description="Its virtual CPUs.", examples=[2])
    memory_gib: Optional[float] = Field(default=None, description="Its memory, in GiB.", examples=[8])
    os: Optional[str] = Field(default=None, description="Its operating system.", examples=["Linux"])
    attributes: Dict[str, JsonValue] = Field(default_factory=dict, description="The other attributes.")
    unit: str = Field(description="The normalized unit.", examples=["gib-month"])
    unit_factor: float = Field(default=1.0, gt=0, description="The normalized units in a raw unit.", examples=[1])
    price: float = Field(ge=0, description="The price of one raw unit.", examples=[0.023])
    currency: Optional[str] = Field(default=None, description="Its currency.", examples=["USD"])
    model: str = Field(description="How it is charged.", examples=["on-demand"])
    term: str = Field(description="Its commitment term.", examples=["none"])
    tier_start: float = Field(default=0.0, ge=0, description="Where its tier starts, in raw units.", examples=[0])
    effective_from: Optional[date] = Field(default=None, description="When it took effect.")
    valid_from: datetime = Field(description="When it was read.")
    valid_to: Optional[datetime] = Field(default=None, description="When a newer version replaced it.")

    @field_validator("provider", mode="before")
    def validate_provider(cls, value: RawValue) -> Optional[str]:
        """Validate the raw provider: a CloudProvider value.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidPriceRowError: If it is not a CloudProvider value.
        """
        try:
            return cls.CHECK.choice(value, "provider", list(CloudProvider))
        except StudyModelError as e:
            raise InvalidPriceRowError("provider", str(value), "a CloudProvider value") from e

    @field_validator("sku_key", "service", mode="before")
    def validate_sku_key_service(cls, value: RawValue, info: ValidationInfo) -> Optional[str]:
        """Validate the raw SKU key and service: a text of 1 to 500 characters.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidPriceRowError: If it is not a text of 1 to 500 characters.
        """
        try:
            return cls.CHECK.text(value, str(info.field_name), 500)
        except StudyModelError as e:
            raise InvalidPriceRowError(str(info.field_name), str(value), "a text of 1 to 500 characters") from e

    @field_validator("family", "region", mode="before")
    def validate_family_region(cls, value: RawValue, info: ValidationInfo) -> Optional[str]:
        """Validate the raw family and region: a text of 0 to 300 characters.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidPriceRowError: If it is not a text of 0 to 300 characters.
        """
        try:
            return cls.CHECK.text(value, str(info.field_name), 300, minimum=0)
        except StudyModelError as e:
            raise InvalidPriceRowError(str(info.field_name), str(value), "a text of 0 to 300 characters") from e

    @field_validator("vcpu", "memory_gib", mode="before")
    def validate_vcpu_memory_gib(cls, value: RawValue, info: ValidationInfo) -> Optional[float]:
        """Validate the raw vcpu and memory GiB: a number of at least 0, or nothing.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidPriceRowError: If it is not a number of at least 0, or nothing.
        """
        try:
            return cls.CHECK.number(value, str(info.field_name), low=0, optional=True)
        except StudyModelError as e:
            raise InvalidPriceRowError(str(info.field_name), str(value), "a number of at least 0, or nothing") from e

    @field_validator("os", "currency", mode="before")
    def validate_os_currency(cls, value: RawValue, info: ValidationInfo) -> Optional[str]:
        """Validate the raw os and currency: a text of 1 to 100 characters, or nothing.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidPriceRowError: If it is not a text of 1 to 100 characters, or nothing.
        """
        try:
            return cls.CHECK.text(value, str(info.field_name), 100, optional=True)
        except StudyModelError as e:
            raise InvalidPriceRowError(
                str(info.field_name), str(value), "a text of 1 to 100 characters, or nothing"
            ) from e

    @field_validator("attributes", mode="before")
    def validate_attributes(cls, value: RawValue) -> Dict[str, JsonValue]:
        """Validate the raw attributes: a mapping of JSON values by name.

        Args:
            value (RawValue): The raw value.

        Returns:
            Dict[str, JsonValue]: The checked value.

        Raises:
            InvalidPriceRowError: If it is not a mapping of JSON values by name.
        """
        try:
            return cls.CHECK.mapping(value, "attributes", "JSON values")
        except StudyModelError as e:
            raise InvalidPriceRowError("attributes", str(value), "a mapping of JSON values by name") from e

    @field_validator("unit", "model", "term", mode="before")
    def validate_terms(cls, value: RawValue, info: ValidationInfo) -> Optional[str]:
        """Validate the raw unit, model and term: a text of 1 to 60 characters.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidPriceRowError: If it is not a text of 1 to 60 characters.
        """
        try:
            return cls.CHECK.text(value, str(info.field_name), 60)
        except StudyModelError as e:
            raise InvalidPriceRowError(str(info.field_name), str(value), "a text of 1 to 60 characters") from e

    @field_validator("unit_factor", mode="before")
    def validate_unit_factor(cls, value: RawValue) -> Optional[float]:
        """Validate the raw unit factor: a number above 0.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidPriceRowError: If it is not a number above 0.
        """
        try:
            return cls.CHECK.number(value, "unit factor", low=0, strict_low=True)
        except StudyModelError as e:
            raise InvalidPriceRowError("unit_factor", str(value), "a number above 0") from e

    @field_validator("price", "tier_start", mode="before")
    def validate_price_tier_start(cls, value: RawValue, info: ValidationInfo) -> Optional[float]:
        """Validate the raw price and tier start: a number of at least 0.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidPriceRowError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, str(info.field_name), low=0)
        except StudyModelError as e:
            raise InvalidPriceRowError(str(info.field_name), str(value), "a number of at least 0") from e

    @field_validator("effective_from", mode="before")
    def validate_effective_from(cls, value: RawValue) -> Optional[date]:
        """Validate the raw effective from: a date, or nothing.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[date]: The checked value.

        Raises:
            InvalidPriceRowError: If it is not a date, or nothing.
        """
        try:
            return cls.CHECK.day(value, "effective from", optional=True)
        except StudyModelError as e:
            raise InvalidPriceRowError("effective_from", str(value), "a date, or nothing") from e

    @field_validator("valid_from", mode="before")
    def validate_valid_from(cls, value: RawValue) -> Optional[datetime]:
        """Validate the raw valid from: a date-time.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[datetime]: The checked value.

        Raises:
            InvalidPriceRowError: If it is not a date-time.
        """
        try:
            return cls.CHECK.moment(value, "valid from")
        except StudyModelError as e:
            raise InvalidPriceRowError("valid_from", str(value), "a date-time") from e

    @field_validator("valid_to", mode="before")
    def validate_valid_to(cls, value: RawValue) -> Optional[datetime]:
        """Validate the raw valid to: a date-time, or nothing.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[datetime]: The checked value.

        Raises:
            InvalidPriceRowError: If it is not a date-time, or nothing.
        """
        try:
            return cls.CHECK.moment(value, "valid to", optional=True)
        except StudyModelError as e:
            raise InvalidPriceRowError("valid_to", str(value), "a date-time, or nothing") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def start(self) -> date:
        """Get the first day the price is in force.

        Returns:
            date: Its effective date, else the day it was read.
        """
        return self.effective_from if self.effective_from is not None else self.valid_from.date()

    def in_force(self, day: date) -> bool:
        """Tell whether the price is in force on a day.

        Args:
            day (date): The day.

        Returns:
            bool: Whether it started by then and was not replaced yet.
        """
        return self.start() <= day and (self.valid_to is None or self.valid_to.date() > day)
