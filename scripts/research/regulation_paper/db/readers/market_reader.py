from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, List, Optional, Sequence

# First Party Imports.
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.models.data.metric_value import MetricValue
from scripts.research.regulation_paper.models.data.share_value import ShareValue
from scripts.research.regulation_paper.models.enums import (
    MarketArea,
    MarketSegment,
    PaperProvider,
    ProviderMetric,
    ShareMetric,
    ShareSource,
)


class MarketReader:
    """Read the market shares and the provider measures of the cloud-survey database.

    Attributes:
        ALL_DEVICES (ClassVar[str]): The device value of shares measured on every device.
        SHARES_QUERY (ClassVar[Path]): The query reading market shares.
        METRICS_QUERY (ClassVar[Path]): The query reading provider measures.
        database (Database): The open database.
        logger (Logger): The reader logger.
    """

    ALL_DEVICES: ClassVar[str] = "all"
    SHARES_QUERY: ClassVar[Path] = Database.QUERY_FOLDER / "market-shares.sql"
    METRICS_QUERY: ClassVar[Path] = Database.QUERY_FOLDER / "provider-metrics.sql"

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the reader.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The reader logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.database = database

    ############################
    # Publicly Exposed Methods #
    ############################

    async def shares(
        self, segment: MarketSegment, area: MarketArea, metric: ShareMetric, source: ShareSource
    ) -> List[ShareValue]:
        """Read the shares of a segment in an area.

        Args:
            segment (MarketSegment): The segment.
            area (MarketArea): The area.
            metric (ShareMetric): What the shares measure.
            source (ShareSource): Who publishes them.

        Returns:
            List[ShareValue]: The shares, by period then label.

        Raises:
            DatabaseError: If the shares cannot be read.
        """
        self.logger.info(
            "Read the shares of a segment in an area (segment=%s, area=%s, metric=%s, source=%s).",
            segment,
            area,
            metric,
            source,
        )
        records = await self.database.select(
            self.SHARES_QUERY,
            segment=segment.value,
            area=area.value,
            device=self.ALL_DEVICES,
            metric=metric.value,
            source=source.value,
        )
        shares = [ShareValue.model_validate(dict(record)) for record in records]
        self.logger.debug("%d %s shares of %s in %s read.", len(shares), source.value, segment.value, area.value)
        return shares

    async def metrics(self, metric: ProviderMetric, providers: Sequence[PaperProvider] = ()) -> List[MetricValue]:
        """Read a measure of the providers.

        Args:
            metric (ProviderMetric): The measure.
            providers (Sequence[PaperProvider]): Only these providers, every one when empty.

        Returns:
            List[MetricValue]: The measures, by provider then period.

        Raises:
            DatabaseError: If the measures cannot be read.
        """
        self.logger.info("Read a measure of the providers (metric=%s, providers=%d).", metric, len(providers))
        records = await self.database.select(
            self.METRICS_QUERY,
            metric=metric.value,
            providers=[provider.value for provider in providers] or None,
        )
        values = [MetricValue.model_validate(dict(record)) for record in records]
        self.logger.debug("%d %s measures read.", len(values), metric.value)
        return values
