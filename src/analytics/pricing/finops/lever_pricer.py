from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Tuple

# First Party Imports.
from models.cloud.enums import CloudProvider, PriceModel, PriceUnit, StorageAccess
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.cloud.prices.profiles.usage_item import UsageItem
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.compare.query import CompareQuery
from models.pricing.enums import FinOpsLever
from models.pricing.finops.offer_scope import OfferScope
from models.pricing.optimise.offer_candidate import OfferCandidate

type Hours = Tuple[float, bool]


class LeverPricer:
    """Apply the FinOps levers that are not prices of their own: office hours, sustained use, negotiated discounts.

    Attributes:
        HOURS_MONTH (ClassVar[float]): The hours a month providers bill (730).
        assumptions (AssumptionSet): The negotiated discounts and the sustained-use rules.
        logger (Logger): The pricer logger.

    Notes:
        - The scope of an item's offers (`scope`) opens the levers that are prices (spot, commitments, ARM, own
          licence, storage tiering) only to the items flagged for them: an interruptible item for spot, a company
          owning its licences for own-licence prices, a storage item read rarely for the colder classes.
        - Office hours (`hours`) shorten a scheduled item's hours: no price is needed.
        - The sustained-use discount (Google) and the negotiated discount (any provider, set by hand) multiply an
          offer's price (`discounted`): the first only on demand and billed per hour, from the share of the month
          the machine runs, the second on every price of the provider.
        - `levers` names the levers an offer's cost uses, the optimiser's baseline being an offer using none.
    """

    HOURS_MONTH: ClassVar[float] = 730.0

    def __init__(self, assumptions: AssumptionSet, logger: Optional[Logger] = None) -> None:
        """Initialize the pricer.

        Args:
            assumptions (AssumptionSet): The negotiated discounts and the sustained-use rules.
            logger (Optional[Logger]): The pricer logger.
        """
        self.assumptions = assumptions
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _sustained(self, offer: OfferCandidate, hours: float, query: CompareQuery) -> float:
        """Get the share of an offer's price billed after the sustained-use discount.

        Args:
            offer (OfferCandidate): The offer.
            hours (float): The hours a month an instance runs.
            query (CompareQuery): The levers asked.

        Returns:
            float: The rule's factor for the share of the month run, 1 when the rule does not apply.
        """
        if not query.pulls(FinOpsLever.SUSTAINED_USE) or offer.model != PriceModel.ON_DEMAND.value:
            return 1.0
        rule = self.assumptions.sustained(offer.provider, f"{offer.offer} {offer.detail}")
        return rule.factor(hours / self.HOURS_MONTH) if rule is not None else 1.0

    def _negotiated(self, provider: CloudProvider, query: CompareQuery) -> float:
        """Get the share of a provider's prices billed after its negotiated discount.

        Args:
            provider (CloudProvider): The provider.
            query (CompareQuery): The levers asked.

        Returns:
            float: The discount's factor, 1 without an enabled discount or when the lever is not asked.
        """
        discount = self.assumptions.discount(provider)
        return discount.factor() if discount is not None and query.pulls(FinOpsLever.NEGOTIATED) else 1.0

    ############################
    # Publicly Exposed Methods #
    ############################

    def scope(self, item: UsageItem, layered: UsageAssumptions, query: CompareQuery, packed: bool) -> OfferScope:
        """Write which offers an item may use.

        Args:
            item (UsageItem): The item.
            layered (UsageAssumptions): Its assumptions, all levels layered.
            query (CompareQuery): The levers asked.
            packed (bool): Whether its machines are packed (commitments are weighed only there, billed every hour).

        Returns:
            OfferScope: The levers open to it.
        """
        tiered = query.pulls(FinOpsLever.TIERING) and item.access is not None
        return OfferScope(
            spot=query.pulls(FinOpsLever.SPOT) and layered.flag("interruptible") and item.unit == PriceUnit.HOUR,
            commitments=query.pulls(FinOpsLever.COMMITMENTS) and packed,
            arm=query.pulls(FinOpsLever.ARM),
            byol=query.pulls(FinOpsLever.BYOL) and layered.flag("own_licences"),
            access=item.access if tiered and item.access is not None else StorageAccess.FREQUENT,
        )

    def hours(self, item: UsageItem, layered: UsageAssumptions, query: CompareQuery) -> Hours:
        """Get the hours a month an item's instances run.

        Args:
            item (UsageItem): The item.
            layered (UsageAssumptions): Its assumptions, all levels layered.
            query (CompareQuery): The levers asked.

        Returns:
            Hours: The hours, and whether office hours shortened them (a scheduled item, lever `schedule`).
        """
        uptime = layered.value("uptime")
        hours = layered.value("hours_per_day") * layered.value("active_days") * uptime
        if not (query.pulls(FinOpsLever.SCHEDULE) and layered.flag("scheduled") and item.unit == PriceUnit.HOUR):
            return hours, False
        office = layered.value("office_hours_per_day") * layered.value("office_days") * uptime
        if office >= hours:
            self.logger.debug("Office hours do not shorten %r (%.0f h against %.0f h).", item.label, office, hours)
            return hours, False
        return office, True

    def discounted(self, offer: OfferCandidate, hours: float, query: CompareQuery) -> OfferCandidate:
        """Apply the sustained-use and negotiated discounts to an offer's price.

        Args:
            offer (OfferCandidate): The offer.
            hours (float): The hours a month an instance runs.
            query (CompareQuery): The levers asked.

        Returns:
            OfferCandidate: The offer at its discounted price (itself when no discount applies).
        """
        factor = self._sustained(offer, hours, query) * self._negotiated(offer.provider, query)
        return offer if factor == 1.0 else offer.model_copy(update={"usd": offer.usd * factor})

    def levers(self, offer: OfferCandidate, hours: float, query: CompareQuery, scheduled: bool) -> List[FinOpsLever]:
        """Name the levers an offer's cost uses.

        Args:
            offer (OfferCandidate): The offer (at its list price).
            hours (float): The hours a month an instance runs.
            query (CompareQuery): The levers asked.
            scheduled (bool): Whether office hours shortened the item's hours.

        Returns:
            List[FinOpsLever]: The offer's own levers, then office hours, sustained use and negotiated discount.
        """
        pulled = [
            *offer.levers(),
            *([FinOpsLever.SCHEDULE] if scheduled else []),
            *([FinOpsLever.SUSTAINED_USE] if self._sustained(offer, hours, query) < 1.0 else []),
            *([FinOpsLever.NEGOTIATED] if self._negotiated(offer.provider, query) < 1.0 else []),
        ]
        return pulled
