from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import Optional, Sequence, Tuple

# First Party Imports.
from gui.selection.pickers.check_picker import CheckPicker
from gui.theme import Theme
from models.cloud.enums import CloudProvider


class RegionPicker(CheckPicker):
    """A drop-down of the regions of the compute prices, by provider: the only regions the compute index keeps.

    Attributes:
        theme (Theme): The application theme (the provider names).
        loaded (bool): Whether the regions offered are those of the stored prices (read when the drop-down first
            opens, and again once new prices were crawled).

    Notes:
        Each value is a `provider|region` pair: a provider with a region picked keeps only its picked regions, the
        others every region. Nothing picked keeps every region of every provider.
    """

    def __init__(self, theme: Theme, logger: Optional[Logger] = None) -> None:
        """Build the picker, without region.

        Args:
            theme (Theme): The application theme.
            logger (Optional[Logger]): The picker logger.
        """
        super().__init__("region", "Every region", "Every region", "Search a region or a provider", logger)
        self.theme = theme
        self.loaded = False

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_regions(self, regions: Sequence[Tuple[CloudProvider, str, int]]) -> None:
        """Offer the regions of the compute prices, those still offered keeping their check.

        Args:
            regions (Sequence[Tuple[CloudProvider, str, int]]): The provider, the region and its machines priced.
        """
        self.set_values(
            {
                f"{provider.value}|{region}": f"{self.theme.provider_label(provider)} · {region} ({count} machines)"
                for provider, region, count in regions
            }
        )
        self.loaded = True
