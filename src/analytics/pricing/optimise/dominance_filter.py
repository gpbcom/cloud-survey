from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Dict, List, Optional, Sequence, Tuple

# First Party Imports.
from models.pricing.optimise.offer_candidate import OfferCandidate


class DominanceFilter:
    """Leave out the offers no configuration should pick: those another offer beats on price and size.

    Attributes:
        logger (Logger): The filter logger.

    Notes:
        - An offer is dominated when another of the same item, provider, region and pricing model is as cheap and as
          large (vCPUs, memory, storage) and better on one of them (`OfferCandidate.dominates`).
        - The offers are compared within an item, provider, region, pricing model and set of FinOps levers: a cheaper
          ARM machine never leaves out the x86 one the baseline (no lever) needs.
        - Offers of the same price and size (the same machine under two keys) keep one: the first listed.
        - The filter is exact for the cheapest configurations: a dominated offer never makes one cheaper. It shrinks
          the catalogue of a hyperscaler by about nine offers in ten, which keeps the ranking and the programme fast.
    """

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the filter.

        Args:
            logger (Optional[Logger]): The filter logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _group(self, offers: Sequence[OfferCandidate]) -> List[OfferCandidate]:
        """Keep the offers of one group no other offer of the group dominates.

        Args:
            offers (Sequence[OfferCandidate]): The offers of one item, provider, region, model and set of levers.

        Returns:
            List[OfferCandidate]: The offers kept, cheapest first.
        """
        kept: List[OfferCandidate] = []
        for offer in sorted(offers, key=lambda candidate: candidate.usd):
            same = any(
                (other.usd, other.vcpu, other.memory_gib, other.storage_gib)
                == (offer.usd, offer.vcpu, offer.memory_gib, offer.storage_gib)
                for other in kept
            )
            if same or any(other.dominates(offer) for other in kept):
                continue
            kept.append(offer)
        return kept

    ############################
    # Publicly Exposed Methods #
    ############################

    def prune(self, offers: Sequence[OfferCandidate]) -> List[OfferCandidate]:
        """Leave out the dominated offers.

        Args:
            offers (Sequence[OfferCandidate]): The offers, of any items, providers, regions and models.

        Returns:
            List[OfferCandidate]: The offers kept, by group then price.
        """
        groups: Dict[Tuple[str, str, str, str, str], List[OfferCandidate]] = {}
        for offer in offers:
            levers = " ".join(sorted(lever.value for lever in offer.levers()))
            groups.setdefault((offer.label, offer.provider.value, offer.region, offer.model, levers), []).append(offer)
        kept = [offer for group in groups.values() for offer in self._group(group)]
        self.logger.info("Dominance filter: %d offers kept of %d (%d groups).", len(kept), len(offers), len(groups))
        if offers and not kept:
            self.logger.warning("Every offer was left out: none is kept.")
        return kept
