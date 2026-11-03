from __future__ import annotations

# Standard Library Imports.
from datetime import date
from functools import partial
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# Third Party Imports.
from PyQt6 import sip
from PyQt6.QtCore import QObject
from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

# First Party Imports.
from crawler.companies.catalog_loader import CompaniesCatalogLoader
from crawler.exception import CompaniesCatalogError
from curated.bundle.bundle_catalogs import BundleCatalogs
from curated.exception import CuratedError
from gui.analysis.financials.tables.latest_values_model import LatestRow
from gui.analysis.financials.tables.latest_values_table import LatestValuesTable
from gui.charts.picker.options.company_options import CompanyChoice
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.companies.companies_catalog import CompaniesCatalog
from models.companies.enums import CompanyIndicator, FinancialMetric, FinancialSource, IndicatorFamily, IndicatorUnit
from models.companies.help.financials_help import FinancialsHelp
from models.companies.values.indicator_value import IndicatorValue
from models.history.chronology import Chronology
from models.markets.markets_catalog import MarketsCatalog
from storage.exception import StorageError
from storage.storage import Storage

type FiguresQuery = Tuple[Tuple[str, ...], Tuple[CompanyIndicator, ...]]
type Documents = Dict[Tuple[str, str, date], Tuple[FinancialSource, Optional[str], Optional[str]]]
type FiguresRead = Tuple[List[IndicatorValue], Documents]


class CompanyFinancialsPanel(QObject):
    """The latest company figures of the Analysis chart: every indicator of the families drawn, with its sources.

    Attributes:
        ESTIMATES (ClassVar[Tuple[str, ...]]): The markers of an estimate or a run-rate in the inputs of a point.
        theme (Theme): The application theme.
        loop (StorageLoop): The storage thread of the GUI.
        helps (FinancialsHelp): The families, titles and explanations of the indicators.
        chronology (Optional[Chronology]): The companies (names, countries).
        choices (List[CompanyChoice]): The key, name and region of every company offered to the chart.
        message (str): Why the company financials cannot be shown, empty when they can.
        note (QLabel): What each indicator drawn is, how it is computed, its caveat.
        table (LatestValuesTable): The latest value of each indicator of the families drawn, with its source.
        figures_body (QWidget): The note over the table, shown under the chart while a company metric is drawn.
        generation (int): The number of the last request (a late answer is dropped).
        logger (Logger): The panel logger.

    Notes:
        - The company indicators are drawn by the Analysis chart (its company metrics). The panel prints, under it,
          the latest value of every indicator of their families for the companies drawn, how each was computed and
          the document it was read from (double-click a row to open it).
        - The data are read through the storage thread (`StorageLoop`), never on the GUI thread, from the stored
          indicators of `CRAWLER_SOURCE=companies` (guide: `docs/analysis/company-financials-and-rd.md`).
    """

    ESTIMATES: ClassVar[Tuple[str, ...]] = ("reported:estimate", "reported:run-rate")

    def __init__(
        self,
        theme: Theme,
        loop: StorageLoop,
        chronology: Optional[Chronology] = None,
        markets: Optional[MarketsCatalog] = None,
        companies: Optional[CompaniesCatalog] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Build the figures, reading nothing until `show_figures`.

        Args:
            theme (Theme): The application theme.
            loop (StorageLoop): The storage thread of the GUI.
            chronology (Optional[Chronology]): The chronology, `data/curated/chronology.json` by default.
            markets (Optional[MarketsCatalog]): The markets catalogue (the region of each company),
                `data/curated/markets.json` by default.
            companies (Optional[CompaniesCatalog]): The companies offered, `data/curated/companies.json` by default.
            logger (Optional[Logger]): The panel logger.
        """
        super().__init__()
        self.theme, self.loop = theme, loop
        self.logger = logger if logger else getLogger(__name__)
        self.generation = 0
        self.message = ""
        self.helps = FinancialsHelp()
        self.choices: List[CompanyChoice] = []
        try:
            self.helps = CompaniesCatalogLoader(self.logger).help()
            bundled = BundleCatalogs(logger=self.logger)
            chronology = chronology or bundled.chronology()
            catalog = markets or bundled.markets()
            for entry in (companies or bundled.companies()).companies:
                company = chronology.company(entry.key) if chronology else None
                region = catalog.region_of(company.country if company else None)
                self.choices.append(
                    (entry.key, company.label if company else entry.key, region.label if region else "Other")
                )
        except (CompaniesCatalogError, CuratedError) as e:
            self.logger.error("The company financials cannot be shown: %s", e)
            self.message = str(e)
        self.chronology = chronology
        self.note = QLabel(self.message)
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        self.table = LatestValuesTable(self.logger)
        self.figures_body = QWidget()
        layout = QVBoxLayout(self.figures_body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.note)
        layout.addWidget(self.table, 1)
        self.logger.debug("Company financials panel built with %d companies.", len(self.choices))

    ############################
    # Internal Helpers Methods #
    ############################

    def _name(self, key: str) -> str:
        """Name a company.

        Args:
            key (str): The company key.

        Returns:
            str: Its name in the chronology, its key otherwise.
        """
        company = self.chronology.company(key) if self.chronology else None
        return company.label if company else key

    def _title(self, indicator: CompanyIndicator) -> str:
        """Name an indicator.

        Args:
            indicator (CompanyIndicator): The indicator.

        Returns:
            str: Its title, its key when it has no help.
        """
        found = self.helps.indicator(indicator)
        return found.title if found else indicator.value

    def _family(self, indicator: CompanyIndicator) -> Optional[IndicatorFamily]:
        """Get the family of an indicator.

        Args:
            indicator (CompanyIndicator): The indicator.

        Returns:
            Optional[IndicatorFamily]: Its family, `None` when it has no help.
        """
        found = self.helps.indicator(indicator)
        return found.family if found else None

    def _members(self, indicators: Sequence[CompanyIndicator]) -> List[CompanyIndicator]:
        """Get the indicators of the families of some indicators.

        Args:
            indicators (Sequence[CompanyIndicator]): The indicators drawn.

        Returns:
            List[CompanyIndicator]: Every indicator of their families (an indicator without help alone), once each.
        """
        members: List[CompanyIndicator] = []
        for indicator in indicators:
            family = self._family(indicator)
            members += [item.indicator for item in self.helps.family_of(family)] if family else [indicator]
        return list(dict.fromkeys(members))

    def _is_estimate(self, point: IndicatorValue) -> bool:
        """Tell whether a point rests on an estimate or a run-rate.

        Args:
            point (IndicatorValue): The point.

        Returns:
            bool: Whether its inputs name one.
        """
        return any(marker in point.inputs for marker in self.ESTIMATES)

    def _basis(self, point: IndicatorValue) -> str:
        """Say what a point rests on.

        Args:
            point (IndicatorValue): The point.

        Returns:
            str: `estimate`, `researched` (annual reports, press) or `filed` (SEC filings, Google Finance).
        """
        if self._is_estimate(point):
            return "estimate"
        return "researched" if "reported:" in point.inputs else "filed"

    def _format(self, value: float, unit: IndicatorUnit) -> str:
        """Print a value.

        Args:
            value (float): The value.
            unit (IndicatorUnit): Its unit.

        Returns:
            str: The value, amounts in millions or billions.
        """
        if unit is IndicatorUnit.CURRENCY:
            size = abs(value)
            if size >= 1e9:
                return f"{value / 1e9:,.2f} bn"
            return f"{value / 1e6:,.1f} m" if size >= 1e6 else f"{value:,.0f}"
        if unit is IndicatorUnit.COUNT:
            return f"{value:,.0f}"
        return f"{value:,.1f} %" if unit is IndicatorUnit.PERCENT else f"{value:,.2f}"

    def _explain(self, indicators: Sequence[CompanyIndicator]) -> str:
        """Explain the indicators drawn, under the chart.

        Args:
            indicators (Sequence[CompanyIndicator]): The indicators.

        Returns:
            str: The formula, meaning and caveat of each, one per line.
        """
        lines: List[str] = []
        for indicator in indicators:
            found = self.helps.indicator(indicator)
            if found is None:
                continue
            caveat = f" {found.caveat}" if found.caveat else ""
            prefix = f"{found.title}: " if len(indicators) > 1 else ""
            lines.append(f"{prefix}{found.formula}. {found.summary}{caveat}")
        return "\n".join(lines)

    async def _read(self, query: FiguresQuery, storage: Storage) -> FiguresRead:
        """Read the latest values of the families drawn and the documents (storage thread).

        Args:
            query (FiguresQuery): The companies and the indicators drawn.
            storage (Storage): The open storage.

        Returns:
            FiguresRead: The latest points of the families, the documents of the companies.
        """
        companies, indicators = query
        latest = await storage.indicators.latest(companies, self._members(indicators))
        documents = await storage.financials.documents(companies)
        return latest, documents

    def _rows(self, latest: Sequence[IndicatorValue], documents: Documents) -> List[LatestRow]:
        """Build the rows of the latest values.

        Args:
            latest (Sequence[IndicatorValue]): The latest point of each series of the families.
            documents (Documents): The documents of the stored lines.

        Returns:
            List[LatestRow]: A row per company, indicator and period, by company then indicator.
        """
        rows: List[LatestRow] = []
        metrics = {metric.value for metric in FinancialMetric}
        for point in sorted(latest, key=lambda item: (self._name(item.company), item.indicator.value)):
            document = (
                documents.get((point.company, point.indicator.value, point.period_end))
                if point.indicator.value in metrics
                else None
            )
            usd = self._format(point.value_usd, point.unit) if point.value_usd is not None else ""
            rows.append(
                (
                    self._name(point.company),
                    self._title(point.indicator),
                    f"{point.granularity.value} {point.period_end.isoformat()}",
                    self._format(point.value, point.unit),
                    point.currency or "",
                    usd,
                    self._basis(point),
                    point.inputs,
                    (document[1] or "") if document else "",
                )
            )
        return rows

    def _on_read(self, generation: int, read: FiguresRead) -> None:
        """Print what was read, unless a later request was made (GUI thread).

        Args:
            generation (int): The number of the request.
            read (FiguresRead): The latest values and the documents.
        """
        if sip.isdeleted(self.table) or generation != self.generation:
            self.logger.debug("Late company figures answer %d dropped.", generation)
            return
        latest, documents = read
        self.table.model_.set_rows(self._rows(latest, documents))
        self.logger.info("%d latest company figures printed.", len(latest))

    def _on_error(self, error: StorageError) -> None:
        """Report a storage error under the chart (GUI thread).

        Args:
            error (StorageError): The error.
        """
        if sip.isdeleted(self.note):
            return
        self.logger.error("The company figures cannot be read: %s", error)
        self.note.setText(f"The company figures cannot be read: {error}")

    ############################
    # Publicly Exposed Methods #
    ############################

    def show_figures(self, companies: Sequence[str], indicators: Sequence[CompanyIndicator]) -> None:
        """Read and print the latest figures of the companies drawn, for the families of the indicators drawn.

        Args:
            companies (Sequence[str]): The companies drawn.
            indicators (Sequence[CompanyIndicator]): The company indicators drawn.
        """
        self.generation += 1
        if self.message:
            self.logger.warning("No company figures: %s", self.message)
            return
        self.note.setText(self._explain(indicators))
        if not companies or not indicators:
            self.logger.debug("No company or indicator drawn: no company figures.")
            self.table.model_.set_rows([])
            return
        self.loop.submit(
            partial(self._read, (tuple(companies), tuple(indicators))),
            partial(self._on_read, self.generation),
            self._on_error,
        )
        self.logger.debug("Reading the figures of %d companies, %d indicators.", len(companies), len(indicators))
