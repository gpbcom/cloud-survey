from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from models.compounding.help.help_entry import HelpEntry
from models.markets.field_check import MarketFieldCheck
from models.pricing.exception import DuplicatePricingEntryError
from models.pricing.glossary.indicator_definition import IndicatorDefinition


class PricingHelp(BaseModel):
    """The explanations of the Price history section, shown in its tooltips and its document.

    Attributes:
        CHECK (ClassVar[MarketFieldCheck]): The checks of the raw fields.
        controls (List[HelpEntry]): The controls (`PricingControl`).
        columns (List[HelpEntry]): The columns of the tables (`PricingColumn`).
        cards (List[HelpEntry]): The cards (`PricingCard`), the views of the results.
        overview (List[HelpEntry]): The headline figures and findings of the overview (`PricingFinding`): the title
            is the caption of a figure, the text the template of its sentence.
        reasons (List[HelpEntry]): Why a service picked is not drawn in the price evolution chart (`LeftOutReason`).
        indicators (List[IndicatorDefinition]): The definition of each indicator (formula, reading, scale,
            example, pitfalls), shown in the popovers and the glossary of the Prices card.

    Notes:
        The file is the `pricing` block of `conf/help.yaml`. A test checks that every enum value is explained.
    """

    CHECK: ClassVar[MarketFieldCheck] = MarketFieldCheck()

    model_config = ConfigDict(frozen=True, extra="forbid")

    controls: List[HelpEntry] = Field(default_factory=list, description="The controls.")
    columns: List[HelpEntry] = Field(default_factory=list, description="The columns of the tables.")
    cards: List[HelpEntry] = Field(default_factory=list, description="The cards.")
    overview: List[HelpEntry] = Field(default_factory=list, description="The figures and findings of the overview.")
    reasons: List[HelpEntry] = Field(default_factory=list, description="Why a service is not drawn.")
    indicators: List[IndicatorDefinition] = Field(default_factory=list, description="The indicator definitions.")

    @field_validator("controls", "columns", "cards", "reasons", "overview", "indicators", mode="before")
    def validate_entries(cls, value: JsonValue, info: ValidationInfo) -> JsonValue:
        """Validate raw entries: a list, each key once.

        Args:
            value (JsonValue): The raw entries.
            info (ValidationInfo): The field validated.

        Returns:
            JsonValue: The entries (validated by their model afterwards).

        Raises:
            InvalidMarketListError: If it is not a list.
            DuplicatePricingEntryError: If a key is explained twice.
        """
        items = cls.CHECK.items(value, f"{info.field_name} help", "mappings with a key, a title and a text")
        seen: List[str] = []
        for item in items:
            key = item.get("key") if isinstance(item, dict) else None
            if isinstance(key, str):
                if key in seen:
                    raise DuplicatePricingEntryError(f"{info.field_name} help", key)
                seen.append(key)
        return items

    ############################
    # Publicly Exposed Methods #
    ############################

    def indicator(self, key: str) -> Optional[IndicatorDefinition]:
        """Get the definition of an indicator.

        Args:
            key (str): The indicator.

        Returns:
            Optional[IndicatorDefinition]: The definition, `None` when there is none.
        """
        return next((definition for definition in self.indicators if definition.key == key), None)

    def entry(self, group: str, key: str) -> Optional[HelpEntry]:
        """Get an explanation.

        Args:
            group (str): The group (`controls`, `columns`, `cards`, `reasons`, `overview`).
            key (str): What is explained.

        Returns:
            Optional[HelpEntry]: The explanation, `None` when there is none.
        """
        entries: List[HelpEntry] = getattr(self, group, [])
        return next((entry for entry in entries if entry.key == key), None)

    def text(self, group: str, key: str) -> str:
        """Get the text of an explanation.

        Args:
            group (str): The group.
            key (str): What is explained.

        Returns:
            str: The text, empty when there is none.
        """
        found = self.entry(group, key)
        return found.text if found else ""

    def title(self, group: str, key: str) -> str:
        """Get the title of an explanation.

        Args:
            group (str): The group.
            key (str): What is explained.

        Returns:
            str: The title, the key itself when there is none.
        """
        found = self.entry(group, key)
        return found.title if found else key
