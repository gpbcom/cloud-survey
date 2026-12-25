from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.exception import InvalidOfferCatalogError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck
from scripts.research.regulation_paper.models.offers.offer_spec import OfferSpec


class OfferCatalog(BaseModel):
    """The offers the price checks read at each provider (`offers.yaml`).

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        egress_concepts (List[str]): The use-case concepts priced by the egress offers (internet egress).
        storage_concepts (List[str]): The use-case concepts priced by the storage offers (object storage).
        egress (List[OfferSpec]): Each provider's internet egress.
        storage (List[OfferSpec]): Each provider's standard object storage.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    egress_concepts: List[str] = Field(
        default_factory=list,
        description="The use-case concepts the egress offers price.",
        examples=[["Content delivery network"]],
    )
    storage_concepts: List[str] = Field(
        default_factory=list,
        description="The use-case concepts the storage offers price.",
        examples=[["Object storage"]],
    )
    egress: List[OfferSpec] = Field(min_length=1, description="Each provider's internet egress.")
    storage: List[OfferSpec] = Field(min_length=1, description="Each provider's standard object storage.")

    @field_validator("egress_concepts", "storage_concepts", mode="before")
    def validate_egress_concepts_storage_concepts(cls, value: RawValue, info: ValidationInfo) -> List[str]:
        """Validate the raw egress concepts and storage concepts: a list of texts of 1 to 200 characters.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            List[str]: The checked value.

        Raises:
            InvalidOfferCatalogError: If it is not a list of texts of 1 to 200 characters.
        """
        try:
            return cls.CHECK.texts(value, str(info.field_name), 200)
        except StudyModelError as e:
            raise InvalidOfferCatalogError(
                str(info.field_name), str(value), "a list of texts of 1 to 200 characters"
            ) from e

    @field_validator("egress", "storage", mode="before")
    def validate_egress_storage(cls, value: RawValue, info: ValidationInfo) -> List[JsonValue]:
        """Validate the raw egress and storage: a list of at least 1 offers.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            List[JsonValue]: The checked value.

        Raises:
            InvalidOfferCatalogError: If it is not a list of at least 1 offers.
        """
        try:
            return cls.CHECK.items(value, str(info.field_name), "offers", minimum=1)
        except StudyModelError as e:
            raise InvalidOfferCatalogError(str(info.field_name), str(value), "a list of at least 1 offers") from e
