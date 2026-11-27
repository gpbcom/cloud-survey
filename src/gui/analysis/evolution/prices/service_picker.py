from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import List, Optional, Sequence

# First Party Imports.
from gui.selection.pickers.check_picker import CheckPicker
from gui.theme import Theme
from models.pricing.evolution.results.priced_product import PricedProduct


class ServicePicker(CheckPicker):
    """A drop-down of checkable priced services, with a search box, to draw one or several services at once.

    Attributes:
        theme (Theme): The application theme (the provider names).

    Notes:
        The services offered change with the providers and the category picked: a service still offered keeps its
        check (`CheckPicker`). Each value is the catalogue product of the service.
    """

    def __init__(self, theme: Theme, logger: Optional[Logger] = None) -> None:
        """Build the picker, without service.

        Args:
            theme (Theme): The application theme.
            logger (Optional[Logger]): The picker logger.
        """
        super().__init__("service", "No service", "No priced service", "Search a service or a provider", logger)
        self.theme = theme

    ############################
    # Publicly Exposed Methods #
    ############################

    def picked_ids(self) -> List[int]:
        """Get the services picked.

        Returns:
            List[int]: Their catalogue products, in the order of the list.
        """
        return [int(value) for value in self.picked()]

    def set_picked_ids(self, ids: Sequence[int]) -> None:
        """Check some services only, telling once.

        Args:
            ids (Sequence[int]): The catalogue products of the services to check, the others being unchecked.
        """
        self.set_picked([str(product_id) for product_id in ids])

    def set_services(self, products: Sequence[PricedProduct]) -> None:
        """Offer some services, those still offered keeping their check.

        Args:
            products (Sequence[PricedProduct]): The services offered, by provider and name.
        """
        self.set_values(
            {str(product.id): f"{self.theme.provider_label(product.provider)} · {product.name}" for product in products}
        )
