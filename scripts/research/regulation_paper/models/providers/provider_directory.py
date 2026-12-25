from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Dict, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from scripts.research.regulation_paper.models.enums import CloudProvider
from scripts.research.regulation_paper.models.exception import InvalidProviderDirectoryError, StudyModelError
from scripts.research.regulation_paper.models.field_check import RawValue, StudyFieldCheck
from scripts.research.regulation_paper.models.providers.provider_info import ProviderInfo


class ProviderDirectory(BaseModel):
    """The display name and colour of each provider (`conf/providers.yaml`).

    Attributes:
        CHECK (ClassVar[StudyFieldCheck]): The checks of the raw fields.
        CYCLE (ClassVar[List[str]]): The colours given, in turn, to the providers missing from the file.
        providers (Dict[CloudProvider, ProviderInfo]): How each provider is shown, by cloud provider.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    CHECK: ClassVar[StudyFieldCheck] = StudyFieldCheck()
    CYCLE: ClassVar[List[str]] = ["#4f8cff", "#e3b341", "#3fb950", "#f85149", "#b26bff", "#ff6fb5", "#39c5cf"]

    providers: Dict[CloudProvider, ProviderInfo] = Field(
        default_factory=dict,
        description="How each provider is shown, by cloud provider.",
        examples=[{CloudProvider.AWS: {"label": "AWS", "color": "#ff9900"}}],
    )

    @field_validator("providers", mode="before")
    def validate_providers(cls, value: RawValue) -> Dict[str, JsonValue]:
        """Validate the raw providers: a mapping keyed by `CloudProvider` values.

        Args:
            value (RawValue): The raw providers, by identifier.

        Returns:
            Dict[str, JsonValue]: The providers, checked.

        Raises:
            InvalidProviderDirectoryError: If it is not a mapping, or a key is not a `CloudProvider` value.
        """
        try:
            providers = cls.CHECK.mapping(value, "providers", "provider displays")
            for provider in providers:
                cls.CHECK.choice(provider, "provider", list(CloudProvider))
        except StudyModelError as e:
            raise InvalidProviderDirectoryError(
                "providers", str(value), "a mapping keyed by CloudProvider values"
            ) from e
        return providers

    ############################
    # Internal Helpers Methods #
    ############################

    def _known(self) -> List[str]:
        """List the identifiers of the cloud providers.

        Returns:
            List[str]: Every `CloudProvider` value.
        """
        return [member.value for member in CloudProvider]

    ############################
    # Publicly Exposed Methods #
    ############################

    def name(self, provider: str) -> str:
        """Name a provider.

        Args:
            provider (str): Its identifier in the database, e.g. `amazon-web-services`.

        Returns:
            str: Its display name, else its identifier.
        """
        info = self.providers.get(CloudProvider(provider)) if provider in self._known() else None
        return info.label if info is not None else provider

    def color(self, provider: str) -> str:
        """Colour a provider.

        Args:
            provider (str): Its identifier in the database.

        Returns:
            str: Its colour, else one of the default cycle (the same for the same identifier).
        """
        info = self.providers.get(CloudProvider(provider)) if provider in self._known() else None
        if info is not None:
            return info.color
        return self.CYCLE[sum(provider.encode("utf-8")) % len(self.CYCLE)]
