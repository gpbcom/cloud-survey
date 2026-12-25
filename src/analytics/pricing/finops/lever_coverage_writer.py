from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Callable, Dict, List, Optional, Sequence

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.compare.query import CompareQuery
from models.pricing.enums import FinOpsLever, LeverStatus, OptimisationMethod
from models.pricing.finops.lever_coverage import LeverCoverage
from models.pricing.finops.offer_scope import OfferScope
from models.pricing.optimise.configuration import Configuration
from models.pricing.optimise.offer_candidate import OfferCandidate

type Scopes = Dict[str, OfferScope]
type Offered = Callable[[OfferCandidate], bool]


class LeverCoverageWriter:
    """Say what each FinOps lever did for a use case at a provider: used, available, missing data, not applicable, off.

    Attributes:
        assumptions (AssumptionSet): The negotiated discounts and the sustained-use rules.
        logger (Logger): The writer logger.

    Notes:
        - A lever is applicable when an item may use it (an interruptible item for spot, a scheduled one for office
          hours, a storage item read rarely for tiering, a company owning its licences for own-licence prices, a
          machine for commitments and ARM, a provider with a rule or a discount for those).
        - An applicable lever is `used` when it lowers the best configuration, `available` when the provider prices
          it but it is not cheaper here, and `missing` when the provider has no price for it: a warning, the
          provider may be cheaper than shown.
    """

    def __init__(self, assumptions: AssumptionSet, logger: Optional[Logger] = None) -> None:
        """Initialize the writer.

        Args:
            assumptions (AssumptionSet): The negotiated discounts and the sustained-use rules.
            logger (Optional[Logger]): The writer logger.
        """
        self.assumptions = assumptions
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _priced(
        self,
        lever: FinOpsLever,
        serving: List[str],
        offers: Sequence[OfferCandidate],
        offered: Offered,
        what: str,
    ) -> List[str]:
        """Write the status and detail of a lever that is a price of its own (spot, commitments, ARM...).

        Args:
            lever (FinOpsLever): The lever.
            serving (List[str]): The items it may serve.
            offers (Sequence[OfferCandidate]): The provider's offers of those items.
            offered (Offered): Whether an offer stands for the lever.
            what (str): What the provider must price, for people.

        Returns:
            List[str]: The status, then the detail.
        """
        if not serving:
            return [LeverStatus.NOT_APPLICABLE.value, f"No item may use it ({lever.value})."]
        found = [offer for offer in offers if offer.label in serving and offered(offer)]
        if found:
            return [LeverStatus.AVAILABLE.value, f"{len(found)} offers for {', '.join(serving)}."]
        return [LeverStatus.MISSING.value, f"No {what} stored for {', '.join(serving)}: the cost may be overstated."]

    def _status(
        self,
        lever: FinOpsLever,
        provider: CloudProvider,
        query: CompareQuery,
        scopes: Scopes,
        scheduled: List[str],
        offers: Sequence[OfferCandidate],
    ) -> List[str]:
        """Write the status and detail of a lever not used by the best configuration.

        Args:
            lever (FinOpsLever): The lever.
            provider (CloudProvider): The provider.
            query (CompareQuery): The levers asked and the method.
            scopes (Scopes): The scope of each item's offers.
            scheduled (List[str]): The items office hours shortened.
            offers (Sequence[OfferCandidate]): The provider's offers of every item.

        Returns:
            List[str]: The status, then the detail.
        """
        machines = [
            label for label, scope in scopes.items() if scope.arm or any(o.label == label and o.vcpu for o in offers)
        ]
        match lever:
            case FinOpsLever.SPOT:
                serving = [label for label, scope in scopes.items() if scope.spot]
                return self._priced(lever, serving, offers, lambda o: FinOpsLever.SPOT in o.levers(), "spot price")
            case FinOpsLever.COMMITMENTS:
                if query.method != OptimisationMethod.MILP:
                    return [LeverStatus.NOT_APPLICABLE.value, "Commitments are weighed by the milp method only."]
                serving = [label for label, scope in scopes.items() if scope.commitments]
                return self._priced(lever, serving, offers, lambda o: o.committed(), "commitment price")
            case FinOpsLever.ARM:
                return self._priced(lever, machines, offers, lambda o: o.arm, "ARM machine")
            case FinOpsLever.BYOL:
                serving = [label for label, scope in scopes.items() if scope.byol]
                return self._priced(lever, serving, offers, lambda o: o.byol, "own-licence price")
            case FinOpsLever.TIERING:
                serving = [label for label, scope in scopes.items() if scope.storage_classes()[1:]]
                return self._priced(lever, serving, offers, lambda o: FinOpsLever.TIERING in o.levers(), "colder class")
            case FinOpsLever.SCHEDULE:
                if scheduled:
                    return [LeverStatus.AVAILABLE.value, f"Office hours for {', '.join(scheduled)}."]
                return [LeverStatus.NOT_APPLICABLE.value, "No item is flagged scheduled."]
            case FinOpsLever.SUSTAINED_USE:
                if not any(rule.provider == provider for rule in self.assumptions.sustained_use):
                    return [LeverStatus.NOT_APPLICABLE.value, f"{provider.value} has no automatic discount."]
                return [LeverStatus.AVAILABLE.value, "Rule-based (published rule), no machine of the rule picked."]
            case FinOpsLever.NEGOTIATED:
                discount = self.assumptions.discount(provider)
                if discount is None or not discount.enabled or discount.percent == 0:
                    return [LeverStatus.NOT_APPLICABLE.value, "No negotiated discount set (not public)."]
                return [LeverStatus.AVAILABLE.value, f"{discount.percent:g} % negotiated (not public)."]
            case _:
                return [LeverStatus.NOT_APPLICABLE.value, ""]

    ############################
    # Publicly Exposed Methods #
    ############################

    def write(
        self,
        provider: CloudProvider,
        query: CompareQuery,
        scopes: Scopes,
        scheduled: List[str],
        offers: Sequence[OfferCandidate],
        best: Optional[Configuration],
    ) -> List[LeverCoverage]:
        """Say what each FinOps lever did at a provider.

        Args:
            provider (CloudProvider): The provider.
            query (CompareQuery): The levers asked and the method.
            scopes (Scopes): The scope of each item's offers (by item label).
            scheduled (List[str]): The items office hours shortened.
            offers (Sequence[OfferCandidate]): The provider's offers of every item (list prices).
            best (Optional[Configuration]): Its best configuration, `None` when none was found.

        Returns:
            List[LeverCoverage]: One coverage per lever, in the order of `FinOpsLever`.
        """
        savings = best.savings() if best is not None else {}
        coverage: List[LeverCoverage] = []
        for lever in FinOpsLever:
            if not query.pulls(lever):
                coverage.append(LeverCoverage(provider=provider, lever=lever, status=LeverStatus.OFF))
                continue
            saved = savings.get(lever, 0.0)
            if saved > 0:
                items = [item.label for item in best.items if lever in item.levers] if best is not None else []
                detail = f"Saves {saved:,.2f} USD a month on {', '.join(dict.fromkeys(items))}."
                coverage.append(
                    LeverCoverage(
                        provider=provider, lever=lever, status=LeverStatus.USED, saved_usd=saved, detail=detail
                    )
                )
                continue
            status, detail = self._status(lever, provider, query, scopes, scheduled, offers)
            coverage.append(LeverCoverage(provider=provider, lever=lever, status=status, detail=detail))
        missing = [entry.lever.value for entry in coverage if entry.status == LeverStatus.MISSING]
        if missing:
            self.logger.warning(
                "%s misses the data of %s: its cost may be overstated.", provider.value, ", ".join(missing)
            )
        self.logger.debug(
            "Lever coverage of %s: %s.",
            provider.value,
            ", ".join(f"{c.lever.value}={c.status.value}" for c in coverage),
        )
        return coverage
