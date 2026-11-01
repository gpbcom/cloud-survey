from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import List, Optional, Set

# First Party Imports.
from models.cloud.enums import CloudProvider, DateSource
from models.niches.config.niche_config import NicheConfig
from models.niches.data.niche_data import NicheData
from models.niches.data.niche_product import NicheProduct
from storage.storage import Storage


class NicheLoader:
    """Read from the database the use profiles of the providers: their products and the domains they cover.

    Attributes:
        config (NicheConfig): The scope of the analysis.
        logger (Logger): The loader logger.

    Notes:
        - Every product with a kept domain is read, live or deleted, dated or not. Only a date published by the
          provider's website (`added_from = website`) counts as a launch year: a date observed by a crawl only means
          "on or before" and is left undated.
        - It is the only class of the analysis opening the database: the computation never does.
    """

    def __init__(self, config: NicheConfig, logger: Optional[Logger] = None) -> None:
        """Initialize the loader.

        Args:
            config (NicheConfig): The scope of the analysis.
            logger (Optional[Logger]): The loader logger.
        """
        self.config = config
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Publicly Exposed Methods #
    ############################

    async def load(self, storage: Storage) -> NicheData:
        """Read the products of every catalogue with their kept domains.

        Args:
            storage (Storage): The open storage.

        Returns:
            NicheData: The products and the kept domains.

        Raises:
            StorageReadError: If the database cannot be read.
        """
        self.logger.debug(
            "Reading the niche data of every catalogue (%d excluded domains).", len(self.config.excluded_domains)
        )
        excluded: Set[str] = set(self.config.excluded_domains)
        products: List[NicheProduct] = []
        domains: Set[str] = set()
        for provider in CloudProvider:
            read = await storage.catalogues.items(provider)
            if read is None:
                self.logger.debug("No catalogue stored for %s.", provider.value)
                continue
            for item in read[1]:
                kept = [domain for domain in item.service_domains if domain not in excluded]
                if not kept:
                    continue
                dated = item.added_from is DateSource.WEBSITE and item.added_at is not None
                products.append(
                    NicheProduct(
                        provider=provider,
                        year=item.added_at.year if dated and item.added_at else None,
                        deleted=item.deleted_at.year if item.deleted_at else None,
                        domains=kept,
                    )
                )
                domains.update(kept)
        if not products:
            self.logger.warning("No catalogue product with a kept domain: crawl and classify the catalogues first.")
        self.logger.info("Niche data read: %d products over %d domains.", len(products), len(domains))
        return NicheData(products=products, domains=sorted(domains))
