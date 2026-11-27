from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Collection, List, Optional, Tuple

# First Party Imports.
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile

type Resolution = Tuple[UsageProfile, List[str]]


class ItemResolver:
    """Adapt a use case to a provider whose catalogue lacks one of its services: a fallback, or the item left out.

    Attributes:
        SEPARATOR (ClassVar[str]): Joins an item's label and its fallback's (`Document database ▸ Replica set`).
        logger (Logger): The resolver logger.

    Notes:
        - An item a provider prices is kept. One it does not price is replaced by its fallbacks (all of them priced
          there), else left out when it is optional, else kept (the provider then misses it, as before).
        - The fallbacks are priced under their own label, the item's label before it, so that two items' fallbacks
          never mix (`priced_items`).
        - A use case keeps its meaning at every provider: a service exclusive to one provider (a managed document
          database, a vector search) is compared with what the others would run instead, and what was replaced or
          left out is said (the notes).
    """

    SEPARATOR: ClassVar[str] = " ▸ "

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the resolver.

        Args:
            logger (Optional[Logger]): The resolver logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _fallbacks(self, item: UsageItem) -> List[UsageItem]:
        """Get an item's fallbacks under their priced labels.

        Args:
            item (UsageItem): The item.

        Returns:
            List[UsageItem]: Its fallbacks, each labelled `<item> ▸ <fallback>`.
        """
        return [
            fallback.model_copy(update={"label": f"{item.label}{self.SEPARATOR}{fallback.label}"})
            for fallback in item.fallbacks
        ]

    ############################
    # Publicly Exposed Methods #
    ############################

    def priced_items(self, profile: UsageProfile) -> List[UsageItem]:
        """Get every item whose prices are read: the use case's items and their fallbacks.

        Args:
            profile (UsageProfile): The use case.

        Returns:
            List[UsageItem]: Its items, then the fallbacks of each, under their priced labels.
        """
        return [*profile.items, *(fallback for item in profile.items for fallback in self._fallbacks(item))]

    def resolve(self, profile: UsageProfile, priced: Collection[str]) -> Resolution:
        """Adapt a use case to what a provider (or a month, or a region) prices.

        Args:
            profile (UsageProfile): The use case.
            priced (Collection[str]): The labels with a price there (fallbacks under their priced labels).

        Returns:
            Resolution: The use case as run there, and what was replaced or left out (a sentence each).
        """
        items: List[UsageItem] = []
        notes: List[str] = []
        for item in profile.items:
            fallbacks = self._fallbacks(item)
            if item.label in priced or (not fallbacks and not item.optional):
                items.append(item)
            elif fallbacks and all(fallback.label in priced for fallback in fallbacks):
                items.extend(fallbacks)
                names = " + ".join(fallback.label.split(self.SEPARATOR, 1)[1] for fallback in fallbacks)
                notes.append(f"{item.label}: no equivalent service, replaced by {names}.")
            elif item.optional:
                notes.append(f"{item.label}: no equivalent service, left out (optional).")
            else:
                items.append(item)
        if notes:
            self.logger.debug("Use case %r adapted: %s", profile.name, " ".join(notes))
        if items and not any(item.label in priced for item in items):
            self.logger.debug("Use case %r: no item priced here.", profile.name)
        return profile.model_copy(update={"items": items}), notes
