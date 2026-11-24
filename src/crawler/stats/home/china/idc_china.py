from __future__ import annotations

# Standard Library Imports.
from pathlib import Path
from typing import ClassVar, Optional, Union

# First Party Imports.
from crawler.stats.home.crawler import BaseQuotedMarketCrawler
from models.stats.home.quoted_catalog import QuotedCatalog


class IdcChinaCrawler(BaseQuotedMarketCrawler):
    """Read the shares of China's public IaaS market IDC publishes, as the press reports them.

    Attributes:
        CATALOGUE (ClassVar[str]): The catalogue file of the crawler.
        source (ClassVar[str]): The firm publishing the figures.

    Notes:
        IDC counts the telecom clouds far higher than Omdia does: the two never compare. A period for which only the
        leaders' total is public keeps that total (`TOP_FIVE`).
    """

    CATALOGUE: ClassVar[str] = "idc-china.yaml"

    name = "idc-china"
    source: ClassVar[str] = "IDC, reported by the press"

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
