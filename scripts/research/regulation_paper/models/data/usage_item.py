from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.exception import InvalidUsageItemError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class UsageItem(BaseModel):
    """One item of a use case (`usage_profiles.items`): what it uses in a month.

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        label (str): What it stands for, e.g. `Web servers`.
        concept (Optional[str]): The service concept priced, if any.
        family (Optional[str]): The price family priced instead, if no concept.
        unit (str): The unit of the quantity, e.g. `hour`.
        quantity (float): The quantity per month.
        minimums (Dict[str, float]): The least `vcpu` or `memory_gib` of a priced item.
        os (Optional[str]): The operating system or engine required, if any.
        model (str): The pricing model wanted.
        term (str): The commitment term wanted.
        fallbacks (List[UsageItem]): The items replacing it, together, where it has no price.
        optional (bool): Whether it is left out where it has neither price nor fallback.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    label: str = Field(description="What it stands for.", examples=["Web servers"])
    concept: Optional[str] = Field(default=None, description="The concept priced.", examples=["Virtual machines"])
    family: Optional[str] = Field(default=None, description="The family priced.", examples=["Compute Instance"])
    unit: str = Field(description="The unit of the quantity.", examples=["hour"])
    quantity: float = Field(ge=0, description="The quantity per month.", examples=[1460])
    minimums: Dict[str, float] = Field(default_factory=dict, description="The least attributes.")
    os: Optional[str] = Field(default=None, description="The operating system required.", examples=["Linux"])
    model: str = Field(default="on-demand", description="The pricing model wanted.", examples=["on-demand"])
    term: str = Field(default="none", description="The commitment term wanted.", examples=["none"])
    fallbacks: List[UsageItem] = Field(default_factory=list, description="The items replacing it.")
    optional: bool = Field(default=False, description="Whether it may be left out.")

    @field_validator("label", mode="before")
    def validate_label(cls, value: RawValue) -> Optional[str]:
        """Validate the raw label: a text of 1 to 200 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidUsageItemError: If it is not a text of 1 to 200 characters.
        """
        try:
            return cls.CHECK.text(value, "label", 200)
        except StudyModelError as e:
            raise InvalidUsageItemError("label", str(value), "a text of 1 to 200 characters") from e

    @field_validator("concept", "family", mode="before")
    def validate_concept_family(cls, value: RawValue, info: ValidationInfo) -> Optional[str]:
        """Validate the raw concept and family: a text of 1 to 200 characters, or nothing.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidUsageItemError: If it is not a text of 1 to 200 characters, or nothing.
        """
        try:
            return cls.CHECK.text(value, str(info.field_name), 200, optional=True)
        except StudyModelError as e:
            raise InvalidUsageItemError(
                str(info.field_name), str(value), "a text of 1 to 200 characters, or nothing"
            ) from e

    @field_validator("unit", "model", "term", mode="before")
    def validate_terms(cls, value: RawValue, info: ValidationInfo) -> Optional[str]:
        """Validate the raw unit, model and term: a text of 1 to 60 characters.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidUsageItemError: If it is not a text of 1 to 60 characters.
        """
        try:
            return cls.CHECK.text(value, str(info.field_name), 60)
        except StudyModelError as e:
            raise InvalidUsageItemError(str(info.field_name), str(value), "a text of 1 to 60 characters") from e

    @field_validator("quantity", mode="before")
    def validate_quantity(cls, value: RawValue) -> Optional[float]:
        """Validate the raw quantity: a number of at least 0.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidUsageItemError: If it is not a number of at least 0.
        """
        try:
            return cls.CHECK.number(value, "quantity", low=0)
        except StudyModelError as e:
            raise InvalidUsageItemError("quantity", str(value), "a number of at least 0") from e

    @field_validator("minimums", mode="before")
    def validate_minimums(cls, value: RawValue) -> Dict[str, float]:
        """Validate the raw minimums: a mapping of finite numbers by name.

        Args:
            value (RawValue): The raw value.

        Returns:
            Dict[str, float]: The checked value.

        Raises:
            InvalidUsageItemError: If it is not a mapping of finite numbers by name.
        """
        try:
            return cls.CHECK.numbers(value, "minimums")
        except StudyModelError as e:
            raise InvalidUsageItemError("minimums", str(value), "a mapping of finite numbers by name") from e

    @field_validator("os", mode="before")
    def validate_os(cls, value: RawValue) -> Optional[str]:
        """Validate the raw os: a text of 1 to 100 characters, or nothing.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidUsageItemError: If it is not a text of 1 to 100 characters, or nothing.
        """
        try:
            return cls.CHECK.text(value, "os", 100, optional=True)
        except StudyModelError as e:
            raise InvalidUsageItemError("os", str(value), "a text of 1 to 100 characters, or nothing") from e

    @field_validator("fallbacks", mode="before")
    def validate_fallbacks(cls, value: RawValue) -> List[JsonValue]:
        """Validate the raw fallbacks: a list of usage items.

        Args:
            value (RawValue): The raw value.

        Returns:
            List[JsonValue]: The checked value.

        Raises:
            InvalidUsageItemError: If it is not a list of usage items.
        """
        try:
            return cls.CHECK.items(value, "fallbacks", "usage items")
        except StudyModelError as e:
            raise InvalidUsageItemError("fallbacks", str(value), "a list of usage items") from e

    @field_validator("optional", mode="before")
    def validate_optional(cls, value: RawValue) -> bool:
        """Validate the raw optional: a boolean.

        Args:
            value (RawValue): The raw value.

        Returns:
            bool: The checked value.

        Raises:
            InvalidUsageItemError: If it is not a boolean.
        """
        try:
            return cls.CHECK.flag(value, "optional")
        except StudyModelError as e:
            raise InvalidUsageItemError("optional", str(value), "a boolean") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def price_key(self) -> str:
        """Identify what decides the item's unit price, so items priced alike are read once.

        Returns:
            str: Its concept or family, unit, model, term, minimums and operating system, as JSON.
        """
        return self.model_dump_json(include={"concept", "family", "unit", "model", "term", "minimums", "os"})
