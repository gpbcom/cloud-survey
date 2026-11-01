from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import List, Optional, Set

# First Party Imports.
from analytics.ecosystems.measures.encroachment import Encroachment
from analytics.ecosystems.measures.multihoming import Multihoming
from analytics.ecosystems.measures.publisher_names import PublisherNames
from models.cloud.enums import CloudProvider
from models.ecosystems.config.ecosystem_config import EcosystemConfig
from models.ecosystems.data.ecosystem_data import EcosystemData
from models.ecosystems.ecosystem_query import EcosystemQuery
from models.ecosystems.ecosystem_report import EcosystemReport
from models.ecosystems.results.category_precedence import CategoryPrecedence
from models.ecosystems.results.encroachment_year import EncroachmentYear


class EcosystemAnalysis:
    """Measure the cooperation between rival clouds through their marketplaces: shared partners and encroachment.

    Attributes:
        config (EcosystemConfig): The scope of the analysis.
        logger (Logger): The analysis logger.

    Notes:
        - Multihoming: a publisher listed on several marketplaces is a partner the rival clouds share. The share of a
          marketplace's publishers also listed on a rival's is the cooperation counterpart of the niche overlap alpha
          (`docs/analysis/market-models/10-niche-dynamics-cooperation.md`, §10.7).
        - Encroachment: a platform launching its own product in a category its partners already held turns a
          complement into a substitute, the sign change of the symbiosis coefficient sigma (§10.3).
        - The computation reads nothing: the loader does.
    """

    def __init__(self, config: EcosystemConfig, logger: Optional[Logger] = None) -> None:
        """Initialize the analysis.

        Args:
            config (EcosystemConfig): The scope of the analysis.
            logger (Optional[Logger]): The analysis logger.
        """
        self.config = config
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Publicly Exposed Methods #
    ############################

    def run(self, query: EcosystemQuery, data: EcosystemData) -> EcosystemReport:
        """Measure the shared partners of every marketplace and the encroachment of every platform.

        Args:
            query (EcosystemQuery): What is computed.
            data (EcosystemData): The listings and products read.

        Returns:
            EcosystemReport: The marketplaces, shared publishers, multihoming degrees, precedences and yearly
                encroachment.
        """
        self.logger.debug(
            "Measuring the ecosystems of %d listings and %d products (%d providers chosen).",
            len(data.listings),
            len(data.products),
            len(query.providers),
        )
        allowed: Optional[Set[CloudProvider]] = set(query.providers) if query.providers else None
        listings = [row for row in data.listings if allowed is None or row.provider in allowed]
        if not listings:
            self.logger.warning("No marketplace listing with a publisher: nothing to measure.")
            return EcosystemReport(query=query)
        names = PublisherNames(self.config)
        multihoming = Multihoming(self.config, names)
        live = multihoming.live(listings)
        encroachment = Encroachment(self.config, names)
        precedences: List[CategoryPrecedence] = []
        yearly: List[EncroachmentYear] = []
        for platform in self.config.platforms:
            if allowed is not None and platform not in allowed:
                continue
            if platform not in live:
                self.logger.warning("No marketplace listing of %s: its encroachment is not measured.", platform.value)
                continue
            found, years = encroachment.measure(platform, listings, data.products)
            precedences.extend(found)
            yearly.extend(years)
        report = EcosystemReport(
            query=query,
            publishers=len(set().union(*live.values())),
            reach=multihoming.reach(listings, live),
            shares=[*multihoming.today(live), *multihoming.series(listings)],
            degrees=multihoming.degrees(live),
            precedences=precedences,
            encroachment=yearly,
        )
        self.logger.info(
            "Ecosystems measured: %d marketplaces, %d publishers, %d categories compared, %d platform years.",
            len(report.reach),
            report.publishers,
            len(precedences),
            len(yearly),
        )
        return report
