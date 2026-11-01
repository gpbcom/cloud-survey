from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Dict, List, Optional, Set, Tuple

# Third Party Imports.
import numpy as np
from numpy.typing import NDArray

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.niches.config.niche_config import NicheConfig
from models.niches.data.niche_data import NicheData
from models.niches.niche_query import NicheQuery
from models.niches.niche_report import NicheReport
from models.niches.results.niche_coverage import NicheCoverage
from models.niches.results.niche_market_year import NicheMarketYear
from models.niches.results.pair_overlap import PairOverlap
from models.niches.results.provider_breadth import ProviderBreadth

type DomainCounts = Dict[CloudProvider, NDArray[np.float64]]


class NicheAnalysis:
    """Measure the niche of every provider and the overlap of every pair, year by year, from the dated catalogues.

    Attributes:
        config (NicheConfig): The scope of the analysis.
        logger (Logger): The analysis logger.

    Notes:
        - The use profile of a provider in a year is the share pᵢₖ of its dated products offered that year (launched
          up to its end, not yet deleted) that fall in domain k. A product counts once in each of its domains.
        - Levins breadth Bᵢ = 1 / Σₖ pᵢₖ², standardized as (Bᵢ - 1) / (n - 1) over the n kept domains.
        - MacArthur-Levins overlap αᵢⱼ = Σₖ pᵢₖpⱼₖ / Σₖ pᵢₖ²: the pressure of j on i, asymmetric.
        - Pianka overlap Oᵢⱼ = Σₖ pᵢₖpⱼₖ / √(Σₖ pᵢₖ² Σₖ pⱼₖ²): symmetric, between 0 and 1.
        - A provider is compared in a year only with enough dated products, so that its profile is not noise.
        - The formulas are those of `docs/analysis/market-models/10-niche-dynamics-cooperation.md` (§10.1).
    """

    def __init__(self, config: NicheConfig, logger: Optional[Logger] = None) -> None:
        """Initialize the analysis.

        Args:
            config (NicheConfig): The scope of the analysis.
            logger (Optional[Logger]): The analysis logger.
        """
        self.config = config
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _coverage(self, data: NicheData, allowed: Optional[Set[CloudProvider]]) -> List[NicheCoverage]:
        """Count each provider's live products, and those dated.

        Args:
            data (NicheData): The products read.
            allowed (Optional[Set[CloudProvider]]): Only these providers, every provider when `None`.

        Returns:
            List[NicheCoverage]: The coverage of each provider with live products, in provider order.
        """
        totals: Dict[CloudProvider, Tuple[int, int]] = {}
        for product in data.products:
            if product.deleted is not None or (allowed is not None and product.provider not in allowed):
                continue
            count, dated = totals.get(product.provider, (0, 0))
            totals[product.provider] = (count + 1, dated + (product.year is not None))
        coverage = [
            NicheCoverage(provider=provider, products=totals[provider][0], dated=totals[provider][1])
            for provider in CloudProvider
            if provider in totals
        ]
        self.logger.debug("Coverage of %d catalogues computed.", len(coverage))
        return coverage

    def _counts(
        self, data: NicheData, year: int, index: Dict[str, int], allowed: Optional[Set[CloudProvider]]
    ) -> Tuple[DomainCounts, Dict[CloudProvider, int]]:
        """Count each provider's dated products offered in a year, per domain.

        Args:
            data (NicheData): The products read.
            year (int): The year.
            index (Dict[str, int]): The position of each kept domain.
            allowed (Optional[Set[CloudProvider]]): Only these providers, every provider when `None`.

        Returns:
            Tuple[DomainCounts, Dict[CloudProvider, int]]: The products per domain, and the products, of each
                provider with enough of them.
        """
        counts: DomainCounts = {}
        products: Dict[CloudProvider, int] = {}
        for product in data.products:
            if product.year is None or product.year > year:
                continue
            if product.deleted is not None and product.deleted <= year:
                continue
            if allowed is not None and product.provider not in allowed:
                continue
            row = counts.setdefault(product.provider, np.zeros(len(index)))
            for domain in product.domains:
                position = index.get(domain)
                if position is not None:
                    row[position] += 1.0
            products[product.provider] = products.get(product.provider, 0) + 1
        kept = {provider: row for provider, row in counts.items() if products[provider] >= self.config.min_products}
        self.logger.debug("%d providers compared in %d.", len(kept), year)
        return kept, {provider: products[provider] for provider in kept}

    def _year(
        self, year: int, counts: DomainCounts, products: Dict[CloudProvider, int], domains: int
    ) -> Tuple[List[ProviderBreadth], List[PairOverlap], Optional[NicheMarketYear]]:
        """Measure the breadths and overlaps of one year.

        Args:
            year (int): The year.
            counts (DomainCounts): The products per domain of each provider compared.
            products (Dict[CloudProvider, int]): The products of each provider compared.
            domains (int): The number of kept domains.

        Returns:
            Tuple[List[ProviderBreadth], List[PairOverlap], Optional[NicheMarketYear]]: The breadths, the overlaps,
                and the summary of the year (`None` with fewer than two providers).
        """
        names = [provider for provider in CloudProvider if provider in counts]
        if not names:
            self.logger.debug("No provider has enough dated products in %d: the year is not measured.", year)
            return [], [], None
        profiles = np.array([counts[name] / counts[name].sum() for name in names])
        gram = profiles @ profiles.T
        own = np.diag(gram)
        alpha = gram / own[:, None]
        pianka = gram / np.sqrt(np.outer(own, own))
        breadths = [
            ProviderBreadth(
                provider=name,
                year=year,
                products=products[name],
                occupied=int((counts[name] > 0).sum()),
                breadth=float(1.0 / own[i]),
                standardized=float(min(1.0, max(0.0, (1.0 / own[i] - 1.0) / max(domains - 1, 1)))),
            )
            for i, name in enumerate(names)
        ]
        overlaps = [
            PairOverlap(
                provider=provider,
                rival=rival,
                year=year,
                alpha=float(alpha[i, j]),
                pianka=float(min(1.0, pianka[i, j])),
            )
            for i, provider in enumerate(names)
            for j, rival in enumerate(names)
            if i != j
        ]
        if len(names) < 2:
            self.logger.debug("Only one provider is compared in %d: the year has no market summary.", year)
            return breadths, overlaps, None
        off = alpha[~np.eye(len(names), dtype=bool)]
        leaders = [i for i, name in enumerate(names) if name in self.config.leaders]
        among = [alpha[i, j] for i in leaders for j in leaders if i != j]
        market = NicheMarketYear(
            year=year,
            providers=len(names),
            median=float(np.median(off)),
            p10=float(np.percentile(off, 10)),
            p90=float(np.percentile(off, 90)),
            leaders=float(np.mean(among)) if among else None,
        )
        self.logger.debug("Year %d measured: %d providers, %d overlaps.", year, len(names), len(overlaps))
        return breadths, overlaps, market

    ############################
    # Publicly Exposed Methods #
    ############################

    def run(self, query: NicheQuery, data: NicheData) -> NicheReport:
        """Measure every niche and overlap, year by year.

        Args:
            query (NicheQuery): What is computed.
            data (NicheData): The products read.

        Returns:
            NicheReport: The coverage, breadths, overlaps and yearly summaries.
        """
        self.logger.debug(
            "Measuring the niches of %d products over %d domains (%d providers chosen).",
            len(data.products),
            len(data.domains),
            len(query.providers),
        )
        allowed = set(query.providers) if query.providers else None
        index = {domain: position for position, domain in enumerate(data.domains)}
        launch_years = [product.year for product in data.products if product.year is not None]
        if not launch_years or not index:
            self.logger.warning("No dated product with a kept domain: nothing to measure.")
            return NicheReport(query=query, domains=len(index), coverage=self._coverage(data, allowed))
        breadths: List[ProviderBreadth] = []
        overlaps: List[PairOverlap] = []
        market: List[NicheMarketYear] = []
        deletions = [product.deleted for product in data.products if product.deleted is not None]
        for year in range(self.config.first_year, max([*launch_years, *deletions]) + 1):
            counts, products = self._counts(data, year, index, allowed)
            year_breadths, year_overlaps, summary = self._year(year, counts, products, len(index))
            breadths.extend(year_breadths)
            overlaps.extend(year_overlaps)
            if summary is not None:
                market.append(summary)
        self.logger.info(
            "Niches measured: %d years, %d breadths, %d overlaps over %d domains.",
            len(market),
            len(breadths),
            len(overlaps),
            len(index),
        )
        return NicheReport(
            query=query,
            domains=len(index),
            coverage=self._coverage(data, allowed),
            breadths=breadths,
            overlaps=overlaps,
            market=market,
        )
