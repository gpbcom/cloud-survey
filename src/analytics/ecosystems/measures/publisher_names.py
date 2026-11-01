from __future__ import annotations

# Standard Library Imports.
import re
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.ecosystems.config.ecosystem_config import EcosystemConfig


class PublisherNames:
    """Compare the publishers of different marketplaces, and tell a provider's own publishers from its partners.

    Attributes:
        PUNCTUATION (ClassVar[re.Pattern[str]]): The characters read as spaces.
        config (EcosystemConfig): The scope of the analysis (its legal suffixes and own publishers).
        suffixes (Set[str]): The legal suffixes.
        cache (Dict[str, str]): The names already compared.
        logger (Logger): The comparer logger.

    Notes:
        - A name is compared in lower case, its punctuation read as spaces, then its trailing legal suffixes dropped
          one by one: "Fortinet, Inc." and "fortinet" are one publisher, and so are "Microsoft Corporation" and
          "Microsoft".
        - A name made only of legal suffixes is kept whole rather than emptied.
        - An own publisher is a name equal to, or starting with a word sequence equal to, one of the configured
          prefixes of the provider ("microsoft" covers "microsoft dynamics 365").
    """

    PUNCTUATION: ClassVar[re.Pattern[str]] = re.compile(r"[\s,.;:()\"'/&+\-]+")

    def __init__(self, config: EcosystemConfig, logger: Optional[Logger] = None) -> None:
        """Initialize the comparer.

        Args:
            config (EcosystemConfig): The scope of the analysis.
            logger (Optional[Logger]): The comparer logger.
        """
        self.config = config
        self.suffixes = set(config.legal_suffixes)
        self.cache: Dict[str, str] = {}
        self.logger = logger if logger else getLogger(__name__)
        if not self.suffixes:
            self.logger.warning("No legal suffix configured: the publisher names are compared whole.")
        self.logger.debug(
            "Publisher-name comparer ready: %d legal suffixes, own publishers of %d providers.",
            len(self.suffixes),
            len(config.own_publishers),
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    def normalize(self, name: str) -> str:
        """Get the name a publisher is compared by.

        Args:
            name (str): The publisher as a marketplace names it.

        Returns:
            str: The compared name, empty for a blank name.
        """
        found = self.cache.get(name)
        if found is not None:
            return found
        words: List[str] = [word for word in self.PUNCTUATION.split(name.lower()) if word]
        kept = list(words)
        while len(kept) > 1 and kept[-1] in self.suffixes:
            kept.pop()
        normalized = " ".join(kept)
        self.cache[name] = normalized
        return normalized

    def own(self, provider: CloudProvider, normalized: str) -> bool:
        """Tell whether a publisher is the provider itself on its own marketplace.

        Args:
            provider (CloudProvider): The provider of the marketplace.
            normalized (str): The compared name of the publisher.

        Returns:
            bool: Whether the name is one of the provider's own publishers.
        """
        return any(
            normalized == prefix or normalized.startswith(f"{prefix} ")
            for prefix in self.config.own_publishers.get(provider, [])
        )
