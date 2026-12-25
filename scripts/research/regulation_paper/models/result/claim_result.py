from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.enums import Verdict
from scripts.research.regulation_paper.models.exception import InvalidClaimResultError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck
from scripts.research.regulation_paper.models.paper.event_marker import EventMarker
from scripts.research.regulation_paper.models.result.evidence_bar import EvidenceBar
from scripts.research.regulation_paper.models.result.evidence_series import EvidenceSeries


class ClaimResult(BaseModel):
    """What the project's data says of a claim: the verdict, the figures behind it and what is missing.

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        key (str): The claim's identifier.
        title (str): The claim's short title.
        statement (str): What the paper claims.
        paper_value (str): The paper's figure.
        paper_source (str): Where the paper says it.
        verdict (Verdict): What the data says.
        observed (str): The figure the data gives, comparable with the paper's.
        finding (str): The conclusion, in one or two sentences.
        method (str): How the claim was tested.
        caveats (List[str]): What limits the verdict.
        sources (List[str]): The data read.
        missing (str): The data the project lacks to test the claim (fully).
        where (List[str]): Where that data can be found.
        chart_title (str): The title of the chart.
        unit (str): The unit of the chart's values.
        series (List[EvidenceSeries]): The dated series of a line chart.
        bars (List[EvidenceBar]): The bars of a bar chart.
        events (List[EventMarker]): The events drawn on a line chart.
        reference (Optional[float]): A reference value drawn dashed (the paper's threshold).
        reference_label (str): The label of the reference.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    key: str = Field(min_length=1, description="The claim's identifier.", examples=["breadth"])
    title: str = Field(min_length=1, description="The claim's short title.", examples=["Services are differentiated"])
    statement: str = Field(default="", description="What the paper claims.", examples=["> 200 products each."])
    paper_value: str = Field(default="", description="The paper's figure.", examples=["> 200 products each"])
    paper_source: str = Field(default="", description="Where the paper says it.", examples=["Section 3.3.1"])
    verdict: Verdict = Field(description="What the data says.", examples=[Verdict.PARTLY_SUPPORTED])
    observed: str = Field(default="", description="The figure the data gives.", examples=["3 of 5 above 200"])
    finding: str = Field(default="", description="The conclusion.", examples=["IBM and Oracle list fewer."])
    method: str = Field(default="", description="How the claim was tested.", examples=["Catalogue products."])
    caveats: List[str] = Field(default_factory=list, description="What limits the verdict.", examples=[["Scope."]])
    sources: List[str] = Field(default_factory=list, description="The data read.", examples=[["Catalogues"]])
    missing: str = Field(default="", description="The data the project lacks.", examples=["Customer bills."])
    where: List[str] = Field(default_factory=list, description="Where to find it.", examples=[["Vantage"]])
    chart_title: str = Field(default="", description="The title of the chart.", examples=["Catalogue products"])
    unit: str = Field(default="", description="The unit of the chart's values.", examples=["products"])
    series: List[EvidenceSeries] = Field(default_factory=list, description="The dated series.")
    bars: List[EvidenceBar] = Field(default_factory=list, description="The bars.")
    events: List[EventMarker] = Field(default_factory=list, description="The events drawn.")
    reference: Optional[float] = Field(default=None, description="A reference value.", examples=[200.0])
    reference_label: str = Field(default="", description="The label of the reference.", examples=["Paper: 200"])

    @field_validator("key", mode="before")
    def validate_key(cls, value: RawValue) -> Optional[str]:
        """Validate the raw key: a text of 1 to 60 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidClaimResultError: If it is not a text of 1 to 60 characters.
        """
        try:
            return cls.CHECK.text(value, "key", 60)
        except StudyModelError as e:
            raise InvalidClaimResultError("key", str(value), "a text of 1 to 60 characters") from e

    @field_validator("title", mode="before")
    def validate_title(cls, value: RawValue) -> Optional[str]:
        """Validate the raw title: a text of 1 to 200 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidClaimResultError: If it is not a text of 1 to 200 characters.
        """
        try:
            return cls.CHECK.text(value, "title", 200)
        except StudyModelError as e:
            raise InvalidClaimResultError("title", str(value), "a text of 1 to 200 characters") from e

    @field_validator(
        "statement",
        "paper_value",
        "paper_source",
        "observed",
        "finding",
        "method",
        "missing",
        "chart_title",
        "unit",
        "reference_label",
        mode="before",
    )
    def validate_texts(cls, value: RawValue, info: ValidationInfo) -> Optional[str]:
        """Validate the raw texts: a text of 0 to 4000 characters.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidClaimResultError: If it is not a text of 0 to 4000 characters.
        """
        try:
            return cls.CHECK.text(value, str(info.field_name), 4000, minimum=0)
        except StudyModelError as e:
            raise InvalidClaimResultError(str(info.field_name), str(value), "a text of 0 to 4000 characters") from e

    @field_validator("verdict", mode="before")
    def validate_verdict(cls, value: RawValue) -> Optional[str]:
        """Validate the raw verdict: a Verdict value.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidClaimResultError: If it is not a Verdict value.
        """
        try:
            return cls.CHECK.choice(value, "verdict", list(Verdict))
        except StudyModelError as e:
            raise InvalidClaimResultError("verdict", str(value), "a Verdict value") from e

    @field_validator("caveats", "sources", "where", mode="before")
    def validate_notes(cls, value: RawValue, info: ValidationInfo) -> List[str]:
        """Validate the raw caveats, sources and where: a list of texts of 1 to 2000 characters.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            List[str]: The checked value.

        Raises:
            InvalidClaimResultError: If it is not a list of texts of 1 to 2000 characters.
        """
        try:
            return cls.CHECK.texts(value, str(info.field_name), 2000)
        except StudyModelError as e:
            raise InvalidClaimResultError(
                str(info.field_name), str(value), "a list of texts of 1 to 2000 characters"
            ) from e

    @field_validator("series", mode="before")
    def validate_series(cls, value: RawValue) -> List[JsonValue]:
        """Validate the raw series: a list of evidence series.

        Args:
            value (RawValue): The raw value.

        Returns:
            List[JsonValue]: The checked value.

        Raises:
            InvalidClaimResultError: If it is not a list of evidence series.
        """
        try:
            return cls.CHECK.items(value, "series", "evidence series")
        except StudyModelError as e:
            raise InvalidClaimResultError("series", str(value), "a list of evidence series") from e

    @field_validator("bars", mode="before")
    def validate_bars(cls, value: RawValue) -> List[JsonValue]:
        """Validate the raw bars: a list of evidence bars.

        Args:
            value (RawValue): The raw value.

        Returns:
            List[JsonValue]: The checked value.

        Raises:
            InvalidClaimResultError: If it is not a list of evidence bars.
        """
        try:
            return cls.CHECK.items(value, "bars", "evidence bars")
        except StudyModelError as e:
            raise InvalidClaimResultError("bars", str(value), "a list of evidence bars") from e

    @field_validator("events", mode="before")
    def validate_events(cls, value: RawValue) -> List[JsonValue]:
        """Validate the raw events: a list of policy events.

        Args:
            value (RawValue): The raw value.

        Returns:
            List[JsonValue]: The checked value.

        Raises:
            InvalidClaimResultError: If it is not a list of policy events.
        """
        try:
            return cls.CHECK.items(value, "events", "policy events")
        except StudyModelError as e:
            raise InvalidClaimResultError("events", str(value), "a list of policy events") from e

    @field_validator("reference", mode="before")
    def validate_reference(cls, value: RawValue) -> Optional[float]:
        """Validate the raw reference: a finite a number, or nothing.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[float]: The checked value.

        Raises:
            InvalidClaimResultError: If it is not a finite a number, or nothing.
        """
        try:
            return cls.CHECK.number(value, "reference", optional=True)
        except StudyModelError as e:
            raise InvalidClaimResultError("reference", str(value), "a finite a number, or nothing") from e
