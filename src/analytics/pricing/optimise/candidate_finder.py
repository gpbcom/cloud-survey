from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Sequence, Tuple

# First Party Imports.
from analytics.pricing.evolution.unit_converter import UnitConverter
from models.cloud.enums import CloudProvider, PriceModel, PriceTerm
from models.cloud.prices.profiles.usage_item import UsageItem
from models.pricing.finops.offer_scope import OfferScope
from models.pricing.optimise.offer_candidate import OfferCandidate
from storage.repositories.pricing.internals.profiles.offer_candidate_parameters import OfferCandidateParameters
from storage.repositories.pricing.profile_cost_queries import ProfileCostQueries


class CandidateFinder:
    """Find the offers an item of a use case may use among every priced service of the providers.

    Attributes:
        CHEAPEST (ClassVar[int]): The cheapest offers read per provider, region and pricing model.
        COMMITTED (ClassVar[Tuple[PriceModel, ...]]): The pricing models of a commitment.
        MINIMUMS (ClassVar[Tuple[str, ...]]): The typed attributes an item may set a minimum to.
        queries (ProfileCostQueries): Reads the offers.
        units (UnitConverter): The units converted to an item's.
        logger (Logger): The finder logger.

    Notes:
        - An offer is matched by capability, not only by the correspondences: a price of a product of the item's
          concept (by its row or its service), of a product in one of the concept's taxonomy categories, or, at a
          provider without product of the concept, of one of its price families (or the item's own family), in a
          unit converted to the item's, its minimums and operating system met (`ProfileCostQueries.OFFER_CANDIDATES`).
          The family path fills the gaps of the correspondences without letting, at a covered provider, an offer of
          another kind in (a database instance as an application server).
        - `relaxed` drops the vCPU and memory minimums (the offers a packed item may combine): the instances of any
          shape whose sum meets them.
        - The scope (`OfferScope`) says which FinOps levers may serve the item: with `commitments`, the reserved,
          savings-plan and commitment prices of every term and payment option are read too, with `spot` the spot
          prices, with `arm` the ARM machines, with `byol` the own-licence prices, and with an `access` past
          frequent the infrequent-access and archive storage classes. The default scope is the list-price baseline.
    """

    CHEAPEST: ClassVar[int] = 200
    COMMITTED: ClassVar[Tuple[PriceModel, ...]] = (PriceModel.RESERVED, PriceModel.SAVINGS_PLAN, PriceModel.COMMITMENT)
    MINIMUMS: ClassVar[Tuple[str, ...]] = ("vcpu", "memory_gib", "storage_gib")

    def __init__(self, queries: ProfileCostQueries, units: UnitConverter, logger: Optional[Logger] = None) -> None:
        """Initialize the finder.

        Args:
            queries (ProfileCostQueries): Reads the offers.
            units (UnitConverter): The units converted to an item's.
            logger (Optional[Logger]): The finder logger.
        """
        self.queries, self.units = queries, units
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _parameters(
        self,
        item: UsageItem,
        providers: Sequence[CloudProvider],
        regions: Sequence[str],
        relaxed: bool,
        scope: OfferScope,
    ) -> OfferCandidateParameters:
        """Write the parameters of an item's offers.

        Args:
            item (UsageItem): The item.
            providers (Sequence[CloudProvider]): The providers.
            regions (Sequence[str]): The only regions read, every region when empty.
            relaxed (bool): Whether the vCPU and memory minimums are dropped (a packed item).
            scope (OfferScope): The FinOps levers that may serve it.

        Returns:
            OfferCandidateParameters: The parameters.
        """
        conversions = self.units.conversions(item.unit.value)
        committed = [model.value for model in self.COMMITTED if scope.commitments and model != item.model]
        spot = [PriceModel.SPOT.value] if scope.spot and item.model != PriceModel.SPOT else []
        models = [item.model.value, *committed, *spot]
        terms = [term.value for term in PriceTerm] if scope.commitments else [item.term.value]
        minimum = item.minimums.get
        return OfferCandidateParameters(
            providers=[provider.value for provider in providers],
            concept=item.concept or "",
            family=item.family,
            units=[unit for unit, _ in conversions],
            factors=[factor for _, factor in conversions],
            models=models,
            terms=terms,
            vcpu=None if relaxed else minimum(self.MINIMUMS[0]),
            memory_gib=None if relaxed else minimum(self.MINIMUMS[1]),
            storage_gib=minimum(self.MINIMUMS[2]),
            os=f"%{item.os}%" if item.os else None,
            regions=list(regions),
            cheapest=self.CHEAPEST,
            arm=scope.arm,
            byol=scope.byol,
            storage_classes=scope.storage_classes(),
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    async def find(
        self,
        item: UsageItem,
        providers: Sequence[CloudProvider],
        regions: Sequence[str] = (),
        relaxed: bool = False,
        scope: Optional[OfferScope] = None,
    ) -> List[OfferCandidate]:
        """Find the offers an item may use.

        Args:
            item (UsageItem): The item.
            providers (Sequence[CloudProvider]): The providers.
            regions (Sequence[str]): The only regions read, every region when empty.
            relaxed (bool): Whether the vCPU and memory minimums are dropped (a packed item).
            scope (Optional[OfferScope]): The FinOps levers that may serve it, the list-price baseline by default.

        Returns:
            List[OfferCandidate]: The offers, by provider, region and price.

        Raises:
            StorageReadError: If they cannot be read.
        """
        if not item.concept and not item.family:
            self.logger.warning("The item %r names no concept nor family: no offer can be matched.", item.label)
            return []
        parameters = self._parameters(item, providers, regions, relaxed, scope or OfferScope())
        rows = await self.queries.offer_candidates(parameters)
        offers = [
            OfferCandidate.model_validate({**row, "label": item.label})
            for row in rows
            if row["provider"] in CloudProvider
        ]
        if not offers:
            self.logger.warning("No offer matches the item %r at %d providers.", item.label, len(providers))
        self.logger.debug(
            "%d offers of %r found (%s, models %s, ARM %s, own licence %s, storage %s).",
            len(offers),
            item.label,
            "relaxed" if relaxed else "strict",
            "/".join(parameters["models"]),
            parameters["arm"],
            parameters["byol"],
            "/".join(parameters["storage_classes"]),
        )
        return offers

    def minimums(self, item: UsageItem) -> Tuple[Optional[Decimal], Optional[Decimal]]:
        """Get the vCPU and memory minimums of an item.

        Args:
            item (UsageItem): The item.

        Returns:
            Tuple[Optional[Decimal], Optional[Decimal]]: Its least vCPUs and memory, `None` when unset.
        """
        return item.minimums.get(self.MINIMUMS[0]), item.minimums.get(self.MINIMUMS[1])
