from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# First Party Imports.
from models.history.chronology import Chronology
from models.trends.chart_axes import ChartAxes
from models.trends.enums import SeriesGrouping
from models.trends.metric_series import MetricSeries


class CompanyLinks:
    """Link the cloud providers to their parent companies, the companies of the company financials.

    Attributes:
        DEFAULT_COMPANIES (ClassVar[Tuple[str, ...]]): The companies drawn per company when none is picked.
        chronology (Optional[Chronology]): The companies of the computing chronology, each with the provider it runs.
        companies_of (Dict[str, str]): The parent company of each provider, by provider key.
        logger (Logger): The links logger.

    Notes:
        - A provider is drawn under its parent company (`SeriesGrouping.COMPANY`), and a company's indicators under
          the providers it runs (`SeriesGrouping.PROVIDER`): AWS and Amazon are one line colour.
        - The links are those of the chronology (`Company.provider`), the source of the company colours too.
    """

    DEFAULT_COMPANIES: ClassVar[Tuple[str, ...]] = ("ibm", "microsoft", "google", "amazon", "oracle", "alibaba")

    def __init__(self, chronology: Optional[Chronology], logger: Optional[Logger] = None) -> None:
        """Read the links of the chronology.

        Args:
            chronology (Optional[Chronology]): The companies, `None` for no link.
            logger (Optional[Logger]): The links logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.chronology = chronology
        self.companies_of: Dict[str, str] = {}
        for company in chronology.companies if chronology else []:
            if company.provider is not None:
                self.companies_of.setdefault(company.provider.value, company.key)
        if not self.companies_of:
            self.logger.warning("No provider is linked to its company: the company lines stay apart.")
        self.logger.debug("%d providers linked to their parent company.", len(self.companies_of))

    ############################
    # Publicly Exposed Methods #
    ############################

    def company_of(self, provider: str) -> Optional[str]:
        """Get the parent company of a provider.

        Args:
            provider (str): The provider key.

        Returns:
            Optional[str]: The company key, `None` for a provider without known parent.
        """
        return self.companies_of.get(provider)

    def providers_of(self, company: str) -> List[str]:
        """Get the providers a company runs.

        Args:
            company (str): The company key.

        Returns:
            List[str]: The provider keys, none for a company without provider.
        """
        return [provider for provider, parent in self.companies_of.items() if parent == company]

    def companies(self, axes: ChartAxes) -> List[str]:
        """Get the companies a chart draws.

        Args:
            axes (ChartAxes): The chart axes.

        Returns:
            List[str]: The companies picked (the default ones when none is) for a chart per company, the parent of
                every linked provider otherwise.
        """
        if axes.series_by is SeriesGrouping.COMPANY:
            return list(axes.companies or self.DEFAULT_COMPANIES)
        return list(dict.fromkeys(self.companies_of.values()))

    def regroup(self, series: Sequence[MetricSeries], companies: Sequence[str]) -> List[MetricSeries]:
        """Draw provider series under their parent company.

        Args:
            series (Sequence[MetricSeries]): The series, one per provider.
            companies (Sequence[str]): The companies drawn.

        Returns:
            List[MetricSeries]: The series of the providers whose parent is drawn, keyed by that parent (the first
                provider of a company when it runs several).
        """
        wanted = set(companies)
        regrouped: List[MetricSeries] = []
        seen: Dict[Tuple[str, Optional[str]], str] = {}
        for one in series:
            company = self.company_of(one.key)
            if company is None or company not in wanted:
                continue
            identity = (company, one.facet)
            if identity in seen:
                self.logger.warning(
                    "%s runs %s and %s: only the first is drawn per company.", company, seen[identity], one.key
                )
                continue
            seen[identity] = one.key
            regrouped.append(one.model_copy(update={"key": company}))
        self.logger.debug("%d of %d provider series drawn under their parent company.", len(regrouped), len(series))
        return regrouped
