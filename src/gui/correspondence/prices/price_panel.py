from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Dict, List, Optional, Sequence, Tuple

# Third Party Imports.
from PyQt6 import sip
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

# First Party Imports.
from gui.catalogues.rows.curated_row_model import CuratedRowValues
from gui.charts.sections.chart_state_store import ChartStateStore
from gui.charts.sections.section.chart_section import ChartSection
from gui.correspondence.prices.concept.free_tier_atlas_view import FreeTierAtlasView
from gui.correspondence.prices.concept.unit_price_view import UnitPriceView
from gui.correspondence.prices.concept.workload_cost_view import WorkloadCostView
from gui.correspondence.prices.service.price_history_chart import PriceHistoryChart
from gui.layout.panes.section_stack import SectionStack
from gui.prices.rows.price_table_view import PriceTableView
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.cloud.enums import CloudProvider
from models.correspondence.rows.concept_member import ConceptMember
from models.correspondence.rows.concept_row import ConceptRow
from models.storage.enums import StorageTable
from storage.exception import StorageError
from storage.storage import Storage


class PricePanel(QWidget):
    """The right panel of the Correspondences tab: the selected concept, then the prices of the selection.

    Attributes:
        edited (pyqtSignal): Emitted with what was written, once a price, a free tier or a profile is changed.
        loop (StorageLoop): The storage thread of the GUI.
        member (Optional[ConceptMember]): The service selected (a pill of the diagram), `None` before.
        concept (Optional[ConceptRow]): The concept row selected, `None` before.
        stored (bool): Whether the concept row is a stored concept (else a taxonomy category).
        generation (int): The number of service selections, so that only the latest one is shown.
        service_label (QLabel): The service selected.
        prices (PriceTableView): Its current prices, a page at a time (region, unit, model filters).
        history (PriceHistoryChart): Its prices over time, or the selected price's.
        free_tiers (PriceTableView): The free tiers of its provider for it.
        unit_prices (UnitPriceView): The unit prices of the services of the concept.
        workload (WorkloadCostView): The monthly cost of a usage profile at the provider columns.
        atlas (FreeTierAtlasView): The free offers of the services of the concept.
        stack (SectionStack): The foldable sections, the concept details on top.
        logger (Logger): The panel logger.

    Notes:
        - A click on a service pill shows its prices (never all at once: a page of 200, filtered), their history
          and its free tiers. A click on a concept row compares the unit prices and shows the free offers of its
          services. The workload costs are computed on demand at the provider columns of the diagram.
        - Each section folds, its state remembered by the store. A late answer for an older selection is dropped.
        - The prices, free tiers and profiles are created, changed and deleted by hand in their sections (New,
          Edit or double-click, Delete).
    """

    edited = pyqtSignal(str)

    def __init__(
        self,
        theme: Theme,
        loop: StorageLoop,
        details: QWidget,
        store: ChartStateStore,
        logger: Optional[Logger] = None,
    ) -> None:
        """Build the panel, empty until a selection.

        Args:
            theme (Theme): The application theme.
            loop (StorageLoop): The storage thread of the GUI.
            details (QWidget): The details of the selected concept, on top.
            store (ChartStateStore): The store of the section states.
            logger (Optional[Logger]): The panel logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.loop = loop
        self.member: Optional[ConceptMember] = None
        self.concept: Optional[ConceptRow] = None
        self.stored = True
        self.generation = 0
        self.service_label = QLabel("Click a service of the diagram to see its prices.")
        self.service_label.setObjectName("muted")
        self.service_label.setWordWrap(True)
        self.prices = PriceTableView(
            theme, loop, StorageTable.SERVICE_PRICES, ["region", "unit", "model"], active=False, logger=self.logger
        )
        self.history = PriceHistoryChart(theme, loop, self.logger)
        self.free_tiers = PriceTableView(theme, loop, StorageTable.FREE_TIERS, active=False, logger=self.logger)
        self.unit_prices = UnitPriceView(loop, self.logger)
        self.workload = WorkloadCostView(loop, self.logger)
        self.atlas = FreeTierAtlasView(loop, self.logger)
        self.stack = SectionStack(scrollable=True, logger=self.logger)
        self.prices.clear("Click a service of the diagram to see its prices.")
        self.free_tiers.clear("Click a service of the diagram to see its free tiers.")
        self._build_layout(details, store)
        self.prices.row_selected.connect(self._on_price_selected)
        for source in (self.prices.edited, self.free_tiers.edited, self.workload.edited):
            source.connect(self._on_edited)
        self.logger.debug("Price panel built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _build_layout(self, details: QWidget, store: ChartStateStore) -> None:
        """Lay the sections out, the concept details on top.

        Args:
            details (QWidget): The details of the selected concept.
            store (ChartStateStore): The store of the section states.
        """
        service = QWidget()
        service_layout = QVBoxLayout(service)
        service_layout.setContentsMargins(0, 0, 0, 0)
        service_layout.addWidget(self.service_label)
        service_layout.addWidget(self.prices, 1)
        sections: List[Tuple[str, str, QWidget, bool, int]] = [
            ("correspondence/details/concept", "Concept details", details, False, 1),
            ("correspondence/prices/service", "Service prices", service, False, 2),
            ("correspondence/prices/history", "Price history", self.history, True, 1),
            ("correspondence/prices/free-tiers", "Free tiers of the service", self.free_tiers, False, 1),
            ("correspondence/prices/unit-prices", "Unit prices of the concept", self.unit_prices, False, 1),
            ("correspondence/prices/workload", "Workload costs", self.workload, False, 2),
            ("correspondence/prices/atlas", "Free-tier atlas of the concept", self.atlas, False, 1),
        ]
        for key, title, body, detachable, weight in sections:
            section = ChartSection(key, title, body, store, logger=self.logger, detachable=detachable)
            self.stack.add_section(section, weight)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)
        self.logger.debug("Price panel laid out: %d sections.", len(sections))

    async def _facets_job(self, storage: Storage, product_id: int) -> Tuple[List[str], List[str]]:
        """Read the regions and the source service names of the prices of a service (storage thread).

        Args:
            storage (Storage): The open storage.
            product_id (int): The catalogue product of the service.

        Returns:
            Tuple[List[str], List[str]]: Its regions, then the names its price sources give it.

        Raises:
            StorageReadError: If they cannot be read.
        """
        self.logger.debug("Reading the regions and source names of the prices of the product %d.", product_id)
        regions = await storage.prices.values("region", {"product_id": [product_id]})
        services = await storage.prices.values("service", {"product_id": [product_id]})
        if not regions:
            self.logger.warning("The product %d has no priced region.", product_id)
        return regions, services

    def _on_facets(self, generation: int, member: ConceptMember, facets: Tuple[List[str], List[str]]) -> None:
        """Offer the regions of a service, and show the free tiers of its names (GUI thread).

        Args:
            generation (int): The selection: an outdated one is dropped.
            member (ConceptMember): The service.
            facets (Tuple[List[str], List[str]]): Its regions and source service names.
        """
        if sip.isdeleted(self) or generation != self.generation:
            self.logger.debug("Outdated service facets of selection %d dropped.", generation)
            return
        regions, services = facets
        self.prices.set_choices("region", regions)
        names: List[str] = sorted({member.name, *services})
        self.free_tiers.set_fixed(
            {"provider": [member.provider.value], "service": list(names)},
            {"provider": member.provider.value, "service": member.name},
        )
        self.logger.debug("Service %s: %d regions, %d source names.", member.name, len(regions), len(services))

    def _on_error(self, error: StorageError) -> None:
        """Report a read which failed (GUI thread).

        Args:
            error (StorageError): The error.
        """
        if sip.isdeleted(self):
            self.logger.warning("Price panel closed before its error was shown: %s", error)
            return
        self.logger.error("The prices of the service cannot be read: %s", error)
        self.service_label.setText(f"The prices of the service cannot be read: {error}")

    def _label(self, member: ConceptMember) -> str:
        """Name a service.

        Args:
            member (ConceptMember): The service.

        Returns:
            str: Its name and provider.
        """
        return f"{member.name} ({member.provider.value})"

    def _on_price_selected(self, row: CuratedRowValues) -> None:
        """Draw the history of the selected price (without selection, the history drawn stays).

        Args:
            row (CuratedRowValues): The selected price, empty without selection.
        """
        if row.get("sku_key") and row.get("provider"):
            provider = CloudProvider(str(row["provider"]))
            label = " \u00b7 ".join(
                str(row[name]) for name in ("service", "region", "unit", "model") if row.get(name) is not None
            )
            self.logger.debug("Price %s selected: drawing its history.", row["sku_key"])
            self.history.show_price(provider, str(row["sku_key"]), label)

    def _show_concept(self, concept: Optional[ConceptRow], stored: bool = True) -> None:
        """Compare the unit prices and show the free offers of the services of a concept row.

        Args:
            concept (Optional[ConceptRow]): The concept row, `None` when it no longer exists.
            stored (bool): Whether it is a stored concept (else a taxonomy category, not compared).
        """
        self.concept, self.stored = concept, stored
        if concept is None:
            self.logger.warning("No concept row: the concept price sections are cleared.")
            self.unit_prices.clear("The concept no longer exists.")
            self.atlas.clear("The concept no longer exists.")
            return
        products = [member.product_id for member in concept.members if not member.deleted]
        if stored:
            self.unit_prices.show_concept(concept.id, concept.name)
        else:
            self.unit_prices.clear(
                "No concept yet: the rows are taxonomy categories. Run the Correspondences matching (Match with AI) "
                "to compare the unit prices of equivalent services."
            )
        self.atlas.show_products(products, concept.name)
        self.logger.debug("Concept price sections of %s shown (%d services).", concept.name, len(products))

    def _on_edited(self, message: str) -> None:
        """Read again what a change made by hand may change.

        Args:
            message (str): What was written.
        """
        self.logger.info("Price change made in the panel: %s", message)
        if self.member is not None:
            self.history.show_service(self.member.product_id, self._label(self.member))
        if self.concept is not None:
            self._show_concept(self.concept, self.stored)
        self.edited.emit(message)

    ############################
    # Publicly Exposed Methods #
    ############################

    def load(self) -> None:
        """Read the usage profiles (the default ones written when missing)."""
        self.logger.debug("Loading the price panel.")
        self.workload.load()

    def show_service(self, member: ConceptMember) -> None:
        """Show the prices, the price history and the free tiers of a service.

        Args:
            member (ConceptMember): The service (a pill of the diagram).
        """
        self.generation += 1
        self.member = member
        generation, product_id = self.generation, member.product_id
        self.logger.info("Showing the prices of %s.", self._label(member))
        self.service_label.setText(
            f"{self._label(member)}: its current prices, a page at a time. Select one to see its history."
        )
        self.prices.set_fixed(
            {"product_id": [product_id]},
            {"provider": member.provider.value, "product_id": product_id, "service": member.name},
        )
        self.history.show_service(product_id, self._label(member))
        self.free_tiers.clear("Reading the free tiers\u2026")
        self.loop.submit(
            lambda storage: self._facets_job(storage, product_id),
            lambda facets: self._on_facets(generation, member, facets),
            self._on_error,
        )

    def show_concept(self, concept: Optional[ConceptRow], stored: bool = True) -> None:
        """Compare the unit prices and show the free offers of the services of a concept row.

        Args:
            concept (Optional[ConceptRow]): The concept row, `None` when it no longer exists.
            stored (bool): Whether it is a stored concept (else a taxonomy category, not compared).
        """
        self.logger.debug("Concept row %s selected (stored: %s).", concept.name if concept else None, stored)
        self._show_concept(concept, stored)

    def set_providers(self, providers: Sequence[CloudProvider]) -> None:
        """Choose the providers the workloads are costed at (the columns of the diagram).

        Args:
            providers (Sequence[CloudProvider]): The providers.
        """
        self.logger.debug("The workloads are costed at %d provider columns.", len(providers))
        self.workload.set_providers(providers)

    def reload(self) -> None:
        """Read the prices of the selection again (after a price crawl)."""
        self.logger.debug("Reloading the price panel.")
        if self.member is not None:
            self.show_service(self.member)
        if self.concept is not None:
            self.show_concept(self.concept, self.stored)
        self.workload.load()

    def sections(self) -> Dict[str, ChartSection]:
        """Get the sections of the panel.

        Returns:
            Dict[str, ChartSection]: Each section, by key.
        """
        return {section.key: section for section in self.stack.stacked_sections()}
