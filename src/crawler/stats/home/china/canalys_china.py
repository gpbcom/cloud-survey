from __future__ import annotations

# Standard Library Imports.
from pathlib import Path
from typing import ClassVar, Optional, Union

# First Party Imports.
from crawler.stats.home.crawler import BaseQuotedMarketCrawler
from models.stats.home.quoted_catalog import QuotedCatalog


class CanalysChinaCrawler(BaseQuotedMarketCrawler):
    """Read the shares of mainland China's cloud infrastructure services Canalys, then Omdia, publish.

    Attributes:
        CATALOGUE (ClassVar[str]): The catalogue file of the crawler.
        source (ClassVar[str]): The firm publishing the figures.

    Notes:
        Omdia revised its history with its release of Q1 2025: that report has `methodology_break` set, and the series
        does not compare across it.
    """

    CATALOGUE: ClassVar[str] = "canalys-china.yaml"

    name = "canalys-china"
    source: ClassVar[str] = "Canalys, then Omdia, reported by the press"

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
