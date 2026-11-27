from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, FrozenSet, List, Optional, Sequence, Tuple

# First Party Imports.
from models.cloud.enums import CloudProvider, FreeTierKind, PriceUnit
from models.cloud.prices.facts.free_tier import FreeTier
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.evolution.unit_duration import UnitDuration
from models.pricing.growth.growth_catalog import GrowthCatalog
from models.pricing.profiles.free_offer import FreeOffer

type ProductNames = Dict[Tuple[CloudProvider, str], List[str]]


class FreeOfferMatcher:
    """Find the free tiers and sign-up credits of the providers that apply to the items of a usage profile.

    Attributes:
        VAGUE (ClassVar[FrozenSet[PriceUnit]]): The units too vague for a quota to apply to an item (`unit`).
        durations (Dict[PriceUnit, UnitDuration]): The hours each unit over time stands for, and its family.
        catalog (GrowthCatalog): The currencies of the credits and the duration of a credit without one.
        logger (Logger): The matcher logger.

    Notes:
        - A quota (always-free, trial) applies to an item when it is offered on one of the products of the item's
          concept at the provider (the same name, its case ignored, or one holding the other), in the item's unit or
          one converted to it (750 free hours of a machine, 5 GiB-months of storage).
        - A credit applies to any item, in US dollars at the catalogue's rate, for its duration (else the catalogue's).
        - A quota or a credit stated without quantity applies to nothing (it cannot be costed).
    """

    VAGUE: ClassVar[FrozenSet[PriceUnit]] = frozenset({PriceUnit.UNIT, PriceUnit.OTHER, PriceUnit.ONE_TIME})

    def __init__(
        self, durations: Dict[PriceUnit, UnitDuration], catalog: GrowthCatalog, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the matcher.

        Args:
            durations (Dict[PriceUnit, UnitDuration]): The hours each unit over time stands for, and its family.
            catalog (GrowthCatalog): The currencies of the credits and the duration of a credit without one.
            logger (Optional[Logger]): The matcher logger.
        """
        self.durations = durations
        self.catalog = catalog
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _factor(self, offered: PriceUnit, wanted: PriceUnit) -> Optional[Decimal]:
        """Get the factor turning a quantity of a unit into another.

        Args:
            offered (PriceUnit): The unit of the quota.
            wanted (PriceUnit): The unit of the item.

        Returns:
            Optional[Decimal]: The factor, `None` when the units do not convert.
        """
        if offered == wanted:
            return Decimal(1)
        source, target = self.durations.get(offered), self.durations.get(wanted)
        if source is None or target is None or source.family != target.family:
            return None
        return Decimal(str(source.hours)) / Decimal(str(target.hours))

    def _named(self, service: str, names: Sequence[str]) -> bool:
        """Say whether a free tier is offered on one of an item's products.

        Args:
            service (str): The service of the free tier.
            names (Sequence[str]): The products of the item's concept at the provider.

        Returns:
            bool: Whether a name is the service's, or holds it, or is held by it.
        """
        offered = service.lower().strip()
        return any(offered == name.lower() or offered in name.lower() or name.lower() in offered for name in names)

    def _quota(self, tier: FreeTier, item: UsageItem, names: Sequence[str]) -> Optional[FreeOffer]:
        """Get the quota of a free tier on an item.

        Args:
            tier (FreeTier): The free tier.
            item (UsageItem): The item.
            names (Sequence[str]): The products of the item's concept at the tier's provider.

        Returns:
            Optional[FreeOffer]: The quota in the item's unit, `None` when it does not apply.
        """
        if tier.quantity is None or tier.unit is None or tier.unit in self.VAGUE:
            return None
        if not self._named(tier.service, names):
            return None
        factor = self._factor(tier.unit, item.unit)
        if factor is None:
            return None
        return FreeOffer(
            provider=tier.provider,
            kind=tier.kind,
            label=item.label,
            quantity=float(tier.quantity * factor),
            days=tier.duration_days if tier.kind != FreeTierKind.ALWAYS_FREE else None,
            service=tier.service,
        )

    def _credit(self, tier: FreeTier) -> Optional[FreeOffer]:
        """Get a sign-up credit in US dollars.

        Args:
            tier (FreeTier): The credit.

        Returns:
            Optional[FreeOffer]: The credit, `None` without amount or in a currency without rate.
        """
        rate = self.catalog.currencies.get((tier.currency or "USD").upper())
        if tier.quantity is None or rate is None:
            self.logger.debug("The credit %s of %s cannot be costed.", tier.free_key, tier.provider.value)
            return None
        return FreeOffer(
            provider=tier.provider,
            kind=FreeTierKind.CREDIT,
            usd=float(tier.quantity) * rate,
            days=tier.duration_days or self.catalog.credit_days,
            service=tier.service,
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    def match(self, profile: UsageProfile, tiers: Sequence[FreeTier], names: ProductNames) -> List[FreeOffer]:
        """Find the free offers applying to a profile.

        Args:
            profile (UsageProfile): The profile.
            tiers (Sequence[FreeTier]): The free tiers and credits of the providers.
            names (ProductNames): The products of each item's concept at each provider, by provider and item label.

        Returns:
            List[FreeOffer]: The quotas of the items and the credits of the providers.
        """
        offers: List[FreeOffer] = []
        unnamed = [
            item.label for item in profile.items if item.concept and not any(label == item.label for _, label in names)
        ]
        if unnamed:
            self.logger.warning("No product named for %s: their free quotas cannot be matched.", ", ".join(unnamed))
        self.logger.debug("Matching %d free tiers to the %d items of %r.", len(tiers), len(profile.items), profile.name)
        for tier in tiers:
            if tier.kind == FreeTierKind.CREDIT:
                credit = self._credit(tier)
                offers.extend([credit] if credit else [])
                continue
            for item in profile.items:
                quota = self._quota(tier, item, names.get((tier.provider, item.label), []))
                offers.extend([quota] if quota else [])
        self.logger.info(
            "%d free offers apply to %r (%d credits).",
            len(offers),
            profile.name,
            sum(1 for offer in offers if offer.kind == FreeTierKind.CREDIT),
        )
        return offers
