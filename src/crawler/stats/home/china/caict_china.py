from __future__ import annotations

# Standard Library Imports.
from pathlib import Path
from typing import ClassVar, Optional, Union

# First Party Imports.
from crawler.stats.home.crawler import BaseQuotedMarketCrawler
from models.stats.home.quoted_catalog import QuotedCatalog


class CaictChinaCrawler(BaseQuotedMarketCrawler):
    """Read the yearly shares of China's public IaaS market the CAICT publishes, as the press reports them.

    Attributes:
        CATALOGUE (ClassVar[str]): The catalogue file of the crawler.
        source (ClassVar[str]): The firm publishing the figures.

    Notes:
        The CAICT white papers mostly show them in images, so these are what the press states of them.
    """

    CATALOGUE: ClassVar[str] = "caict-china.yaml"

    name = "caict-china"
    source: ClassVar[str] = "CAICT, reported by the press"

    def __init__(
        self,
        crawldir: Optional[Union[str, Path]] = None,
        interval: float = 300.0,
        catalog: Optional[QuotedCatalog] = None,
    ) -> None:
        """Initialize the crawler.

        Args:
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
            catalog (Optional[QuotedCatalog]): What to read, the file `CATALOGUE` by default.

        Raises:
            StatsCatalogFileError: If the default catalogue cannot be loaded.
        """
        super().__init__(crawldir=crawldir, interval=interval, catalog=catalog)
