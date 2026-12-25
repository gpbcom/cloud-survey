from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.enums import CheckKind
from scripts.research.regulation_paper.models.exception import InvalidClaimSpecError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck


class ClaimSpec(BaseModel):
    """A claim of the paper, as `claims.yaml` writes it.

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        key (str): Its identifier.
        title (str): Its short title.
        statement (str): What the paper claims.
        paper_value (str): The paper's figure.
        paper_source (str): Where the paper says it.
        check (Optional[CheckKind]): The test run on the project's data, `None` when it cannot be tested.
        parameters (Dict[str, float]): The thresholds of the verdict.
        missing (str): The data the project lacks to test it (fully).
        where (List[str]): Where that data can be found.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()

    key: str = Field(min_length=1, description="Its identifier.", examples=["egress-share"])
    title: str = Field(min_length=1, description="Its short title.", examples=["Egress fees are too small"])
    statement: str = Field(description="What the paper claims.", examples=["Egress costs < 0.4% of a year's bill."])
    paper_value: str = Field(description="The paper's figure.", examples=["< 0.4% of a year's bill"])
    paper_source: str = Field(default="", description="Where the paper says it.", examples=["Section 5.2.4"])
    check: Optional[CheckKind] = Field(default=None, description="The test run.", examples=[CheckKind.EGRESS_SHARE])
    parameters: Dict[str, float] = Field(
        default_factory=dict, description="The thresholds of the verdict.", examples=[{"threshold_pct": 0.4}]
    )
    missing: str = Field(default="", description="The data the project lacks.", examples=["Customer bills."])
    where: List[str] = Field(default_factory=list, description="Where to find it.", examples=[["Vantage"]])

    @field_validator("key", mode="before")
    def validate_key(cls, value: RawValue) -> Optional[str]:
        """Validate the raw key: a text of 1 to 60 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidClaimSpecError: If it is not a text of 1 to 60 characters.
        """
        try:
            return cls.CHECK.text(value, "key", 60)
        except StudyModelError as e:
            raise InvalidClaimSpecError("key", str(value), "a text of 1 to 60 characters") from e

    @field_validator("title", mode="before")
    def validate_title(cls, value: RawValue) -> Optional[str]:
        """Validate the raw title: a text of 1 to 200 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidClaimSpecError: If it is not a text of 1 to 200 characters.
        """
        try:
            return cls.CHECK.text(value, "title", 200)
        except StudyModelError as e:
            raise InvalidClaimSpecError("title", str(value), "a text of 1 to 200 characters") from e

    @field_validator("statement", "paper_value", mode="before")
    def validate_statement_paper_value(cls, value: RawValue, info: ValidationInfo) -> Optional[str]:
        """Validate the raw statement and paper value: a text of 1 to 2000 characters.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidClaimSpecError: If it is not a text of 1 to 2000 characters.
        """
        try:
            return cls.CHECK.text(value, str(info.field_name), 2000)
        except StudyModelError as e:
            raise InvalidClaimSpecError(str(info.field_name), str(value), "a text of 1 to 2000 characters") from e

    @field_validator("paper_source", "missing", mode="before")
    def validate_paper_source_missing(cls, value: RawValue, info: ValidationInfo) -> Optional[str]:
        """Validate the raw paper source and missing: a text of 0 to 2000 characters.

        Args:
            value (RawValue): The raw value.
            info (ValidationInfo): The field validated.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidClaimSpecError: If it is not a text of 0 to 2000 characters.
        """
        try:
            return cls.CHECK.text(value, str(info.field_name), 2000, minimum=0)
        except StudyModelError as e:
            raise InvalidClaimSpecError(str(info.field_name), str(value), "a text of 0 to 2000 characters") from e

    @field_validator("check", mode="before")
    def validate_check(cls, value: RawValue) -> Optional[str]:
        """Validate the raw check: a CheckKind value, or nothing.

        Args:
            value (RawValue): The raw value.

        Returns:
            Optional[str]: The checked value.

        Raises:
            InvalidClaimSpecError: If it is not a CheckKind value, or nothing.
        """
        try:
            return cls.CHECK.choice(value, "check", list(CheckKind), optional=True)
        except StudyModelError as e:
            raise InvalidClaimSpecError("check", str(value), "a CheckKind value, or nothing") from e

    @field_validator("parameters", mode="before")
    def validate_parameters(cls, value: RawValue) -> Dict[str, float]:
        """Validate the raw parameters: a mapping of finite numbers by name.

        Args:
            value (RawValue): The raw value.

        Returns:
            Dict[str, float]: The checked value.

        Raises:
            InvalidClaimSpecError: If it is not a mapping of finite numbers by name.
        """
        try:
            return cls.CHECK.numbers(value, "parameters")
        except StudyModelError as e:
            raise InvalidClaimSpecError("parameters", str(value), "a mapping of finite numbers by name") from e

    @field_validator("where", mode="before")
    def validate_where(cls, value: RawValue) -> List[str]:
        """Validate the raw where: a list of texts of 1 to 300 characters.

        Args:
            value (RawValue): The raw value.

        Returns:
            List[str]: The checked value.

        Raises:
            InvalidClaimSpecError: If it is not a list of texts of 1 to 300 characters.
        """
        try:
            return cls.CHECK.texts(value, "where", 300)
        except StudyModelError as e:
            raise InvalidClaimSpecError("where", str(value), "a list of texts of 1 to 300 characters") from e

    ############################
    # Publicly Exposed Methods #
    ############################

    def parameter(self, name: str) -> float:
        """Get a threshold of the verdict.

        Args:
            name (str): The parameter.

        Returns:
            float: Its value.

        Raises:
            KeyError: If `claims.yaml` does not set it.
        """
        if name not in self.parameters:
            raise KeyError(f"The claim {self.key!r} sets no parameter {name!r} in claims.yaml.")
        return self.parameters[name]
