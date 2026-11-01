from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import List, Optional, Set

# First Party Imports.
from models.cloud.enums import DateSource
from models.ecosystems.config.ecosystem_config import EcosystemConfig
from models.ecosystems.data.ecosystem_data import EcosystemData
from models.ecosystems.data.platform_product import PlatformProduct
from storage.storage import Storage


class EcosystemLoader:
    """Read from the database the marketplace listings and the platforms' own products.

    Attributes:
        config (EcosystemConfig): The scope of the analysis.
        logger (Logger): The loader logger.

    Notes:
        - Every listing with a publisher is read, live or delisted, reduced to its publisher, dates and categories
          (`MatrixRepository.publisher_listings`).
        - The products are those of the configured platforms with a kept category. Only a date published by the
          provider's website (`added_from = website`) counts as a launch year.
        - It is the only class of the analysis opening the database: the computation never does.
    """

    def __init__(self, config: EcosystemConfig, logger: Optional[Logger] = None) -> None:
        """Initialize the loader.

        Args:
            config (EcosystemConfig): The scope of the analysis.
            logger (Optional[Logger]): The loader logger.
        """
        self.config = config
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def load(self, storage: Storage) -> EcosystemData:
        """Read the listings and the platforms' products.

        Args:
            storage (Storage): The open storage.

        Returns:
            EcosystemData: The listings and the products.

        Raises:
            StorageReadError: If the database cannot be read.
        """
        self.logger.debug(
            "Reading the ecosystem data of %d platforms (%d excluded categories).",
            len(self.config.platforms),
            len(self.config.excluded_categories),
        )
        listings = await storage.matrices.publisher_listings()
        excluded: Set[str] = set(self.config.excluded_categories)
        products: List[PlatformProduct] = []
        for provider in self.config.platforms:
            read = await storage.catalogues.items(provider)
            if read is None:
                self.logger.debug("No catalogue stored for %s.", provider.value)
                continue
            for item in read[1]:
                kept = [category for category in item.service_categories if category not in excluded]
                if not kept:
                    continue
                dated = item.added_from is DateSource.WEBSITE and item.added_at is not None
                products.append(
                    PlatformProduct(
                        provider=provider,
                        year=item.added_at.year if dated and item.added_at else None,
                        deleted=item.deleted_at.year if item.deleted_at else None,
                        categories=kept,
                    )
                )
        if not products:
            self.logger.warning("No platform product with a kept category: crawl and classify the catalogues first.")
        self.logger.info("Ecosystem data read: %d listings, %d platform products.", len(listings), len(products))
        return EcosystemData(listings=listings, products=products)
