from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.enums import PolicyEvent
from scripts.research.regulation_paper.models.exception import InvalidPaperSpecError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck
from scripts.research.regulation_paper.models.paper.claim_spec import ClaimSpec
from scripts.research.regulation_paper.models.paper.event_marker import EventMarker


class PaperSpec(BaseModel):
    """The paper validated: its reference, the dated events and its claims (`claims.yaml`).

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        title (str): Its title.
        authors (str): Its authors.
        year (int): Its publication year.
        journal (str): Where it was published.
        doi (str): Its DOI.
        funding (str): Who funded it.
        events (List[EventMarker]): The price and policy events its predictions are compared with.
        claims (List[ClaimSpec]): Its claims, in the order they are shown.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    title: str = Field(min_length=1, description="Its title.", examples=["Economic analysis of …"])
    authors: str = Field(description="Its authors.", examples=["Joshua S. Gans, Mikaël Hervé, Muath Masri"])
    year: int = Field(description="Its publication year.", examples=[2023])
    journal: str = Field(description="Where it was published.", examples=["European Competition Journal 19(3)"])
    doi: str = Field(description="Its DOI.", examples=["10.1080/17441056.2023.2228668"])
    funding: str = Field(default="", description="Who funded it.", examples=["Amazon Web Services"])
    events: List[EventMarker] = Field(default_factory=list, description="The dated events.")
    claims: List[ClaimSpec] = Field(min_length=1, description="Its claims.")

    @field_validator("title", "authors", "journal", mode="before")
    def validate_references(cls, value: RawValue, info: ValidationInfo) -> Optional[str]:
        """Validate the raw title, authors and journal: a text of 1 to 300 characters.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidPaperSpecError: If it is not a text of 1 to 300 characters.
        """
        try:
            return cls.CHECK.text(value, str(info.field_name), 300)
        except StudyModelError as e:
            raise InvalidPaperSpecError(str(info.field_name), str(value), "a text of 1 to 300 characters") from e

    @field_validator("doi", mode="before")
    def validate_doi(cls, value: RawValue) -> Optional[str]:
        """Validate the raw doi: a text of 1 to 100 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidPaperSpecError: If it is not a text of 1 to 100 characters.
        """
        try:
            return cls.CHECK.text(value, "doi", 100)
        except StudyModelError as e:
            raise InvalidPaperSpecError("doi", str(value), "a text of 1 to 100 characters") from e

    @field_validator("year", mode="before")
    def validate_year(cls, value: RawValue) -> Optional[float]:
        """Validate the raw year: a whole number from 1990 to 2100.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidPaperSpecError: If it is not a whole number from 1990 to 2100.
        """
        try:
            return cls.CHECK.number(value, "year", low=1990, high=2100, integer=True)
        except StudyModelError as e:
            raise InvalidPaperSpecError("year", str(value), "a whole number from 1990 to 2100") from e

    @field_validator("funding", mode="before")
    def validate_funding(cls, value: RawValue) -> Optional[str]:
        """Validate the raw funding: a text of 0 to 300 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidPaperSpecError: If it is not a text of 0 to 300 characters.
        """
        try:
            return cls.CHECK.text(value, "funding", 300, minimum=0)
        except StudyModelError as e:
            raise InvalidPaperSpecError("funding", str(value), "a text of 0 to 300 characters") from e

    @field_validator("events", mode="before")
    def validate_events(cls, value: RawValue) -> List[JsonValue]:
        """Validate the raw events: a list of policy events.

        Args:
            value (RawValue): The raw value.

        Returns:
            List[JsonValue]: The checked value.

        Raises:
            InvalidPaperSpecError: If it is not a list of policy events.
        """
        try:
            return cls.CHECK.items(value, "events", "policy events")
        except StudyModelError as e:
            raise InvalidPaperSpecError("events", str(value), "a list of policy events") from e

    @field_validator("claims", mode="before")
    def validate_claims(cls, value: RawValue) -> List[JsonValue]:
        """Validate the raw claims: a list of at least 1 claims.

        Args:
            value (RawValue): The raw value.

        Returns:
            List[JsonValue]: The checked value.

        Raises:
            InvalidPaperSpecError: If it is not a list of at least 1 claims.
        """
        try:
            return cls.CHECK.items(value, "claims", "claims", minimum=1)
        except StudyModelError as e:
            raise InvalidPaperSpecError("claims", str(value), "a list of at least 1 claims") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def event(self, event: PolicyEvent) -> Optional[EventMarker]:
        """Find a dated event.

        Args:
            event (PolicyEvent): The event.

        Returns:
            Optional[EventMarker]: The event, `None` when `claims.yaml` does not date it.
        """
        return next((marker for marker in self.events if marker.event == event), None)
