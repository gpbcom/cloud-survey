from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Sequence, Tuple

# Third Party Imports.
from PyQt6 import sip
from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

# First Party Imports.
from analytics.prices.insights.free_tier_atlas import FreeTierAtlas
from gui.correspondence.prices.concept.result_table import ResultTable
from gui.storage_bridge.storage_loop import StorageLoop
from models.cloud.prices.analysis.free_offer import FreeOffer
from storage.exception import StorageError


class FreeTierAtlasView(QWidget):
    """The free offers of the equivalent services of a concept: free tiers, free usage tiers and free services.

    Attributes:
        COLUMNS (ClassVar[List[Tuple[str, str]]]): The header and the field of each column.
        loop (StorageLoop): The storage thread of the GUI.
        generation (int): The number of reads asked for, so that only the latest one is shown.
        caption (QLabel): What the table shows, or why it is empty.
        table (ResultTable): One line per offer.
        logger (Logger): The view logger.

    Notes:
        An offer comes from a provider's free tiers, from a price of 0 (a free usage tier, a free plan) or from a
        curated statement that the service is free (`FreeTierAtlas`).
    """

    COLUMNS: ClassVar[List[Tuple[str, str]]] = [
        ("Provider", "provider"),
        ("Service", "service"),
        ("Kind", "kind"),
        ("Quantity", "quantity"),
        ("Unit", "unit"),
        ("Period", "period"),
        ("Conditions", "conditions"),
        ("From", "origin"),
    ]

    def __init__(self, loop: StorageLoop, logger: Optional[Logger] = None) -> None:
        """Build an empty view.

        Args:
            loop (StorageLoop): The storage thread of the GUI.
            logger (Optional[Logger]): The view logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.loop = loop
        self.generation = 0
        self.caption = QLabel()
        self.caption.setObjectName("muted")
        self.caption.setWordWrap(True)
        self.table = ResultTable(self.COLUMNS, self.logger)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.caption)
        layout.addWidget(self.table, 1)
        self.clear("Select a concept row of the diagram to see the free offers of its services.")
        self.logger.debug("Free-tier atlas view built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _on_offers(self, generation: int, name: str, offers: List[FreeOffer]) -> None:
        """Show the free offers of a concept (GUI thread).

        Args:
            generation (int): The read: an outdated one is dropped.
            name (str): The concept.
            offers (List[FreeOffer]): Its offers.
        """
        if sip.isdeleted(self) or generation != self.generation:
            self.logger.debug("Outdated free offers of read %d dropped.", generation)
            return
        self.table.set_rows([offer.model_dump(mode="json") for offer in offers])
        if not offers:
            self.logger.warning("No service of the concept %s has a free offer.", name)
            self.caption.setText(f"{name}: no free offer is known for its services.")
            return
        providers = len({offer.provider for offer in offers})
        offer_word = "offer" if len(offers) == 1 else "offers"
        provider_word = "provider" if providers == 1 else "providers"
        self.caption.setText(f"{name}: {len(offers)} free {offer_word} at {providers} {provider_word}.")
        self.logger.info("Free offers of %s shown: %d at %d providers.", name, len(offers), providers)

    def _on_error(self, error: StorageError) -> None:
        """Report a read which failed (GUI thread).

        Args:
            error (StorageError): The error.
        """
        if sip.isdeleted(self):
            self.logger.warning("Free-tier atlas view closed before its error was shown: %s", error)
            return
        self.logger.error("The free offers cannot be read: %s", error)
        self.caption.setText(f"The free offers cannot be read: {error}")

    ############################
    # Publicly Exposed Methods #
    ############################

    def clear(self, message: str) -> None:
        """Show nothing (a late answer of the former selection is dropped).

        Args:
            message (str): Why.
        """
        self.generation += 1
        self.table.set_rows([])
        self.caption.setText(message)
        self.logger.debug("Free offers cleared: %s", message)

    def show_products(self, product_ids: Sequence[int], name: str) -> None:
        """Show the free offers of the services of a concept.

        Args:
            product_ids (Sequence[int]): The catalogue products of its services.
            name (str): The concept, for the caption.
        """
        if not product_ids:
            self.logger.warning("The concept %s has no service: no free offer to read.", name)
            self.clear(f"{name}: no service to look up.")
            return
        self.generation += 1
        generation, products = self.generation, list(product_ids)
        self.caption.setText(f"{name}: reading the free offers\u2026")
        self.logger.debug("Reading the free offers of %d services.", len(products))
        self.loop.submit(
            lambda storage: FreeTierAtlas(storage, self.logger).atlas(products),
            lambda offers: self._on_offers(generation, name, offers),
            self._on_error,
        )
