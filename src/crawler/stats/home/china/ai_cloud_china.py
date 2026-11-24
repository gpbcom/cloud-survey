from __future__ import annotations

# Standard Library Imports.
from pathlib import Path
from typing import ClassVar, Optional, Union

# First Party Imports.
from crawler.stats.home.crawler import BaseQuotedMarketCrawler
from models.stats.home.quoted_catalog import QuotedCatalog


class AiCloudChinaCrawler(BaseQuotedMarketCrawler):
    """Read the shares of China's large model calls (IDC) and AI cloud services (Omdia).

    Attributes:
        CATALOGUE (ClassVar[str]): The catalogue file of the crawler.
        source (ClassVar[str]): The firm publishing the figures.

    Notes:
        This is the only measure of Volcano Engine's position. These are shares of AI usage or AI revenue, not of the
        cloud market, and each has its own segment.
    """

    CATALOGUE: ClassVar[str] = "china-ai-cloud.yaml"

    name = "china-ai-cloud"
    source: ClassVar[str] = "IDC and Omdia on China's AI cloud, reported by the press"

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
