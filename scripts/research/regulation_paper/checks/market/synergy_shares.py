from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# First Party Imports.
from scripts.research.regulation_paper.db.readers.market_reader import MarketReader
from scripts.research.regulation_paper.models.data.share_value import ShareValue
from scripts.research.regulation_paper.models.enums import (
    Granularity,
    MarketArea,
    MarketSegment,
    ShareMetric,
    ShareSource,
    SynergyLabel,
)


class SynergyShares:
    """Read the Synergy Research Group cloud shares of a label, one value per period.

    Attributes:
        SEGMENT (ClassVar[MarketSegment]): The market segment of the cloud shares.
        market (MarketReader): Reads the market shares.
        logger (Logger): The reader logger.

    Notes:
        A period read twice keeps its quarterly value over a yearly one, and a published value over an estimate.
    """

    SEGMENT: ClassVar[MarketSegment] = MarketSegment.CLOUD

    def __init__(self, market: MarketReader, logger: Optional[Logger] = None) -> None:
        """Initialize the reader.

        Args:
            market (MarketReader): Reads the market shares.
            logger (Optional[Logger]): The reader logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.market = market

    ############################
    # Internal Helpers Methods #
    ############################

    def _rank(self, value: ShareValue) -> Tuple[bool, bool]:
        """Rank two values of one period.

        Args:
            value (ShareValue): A value.

        Returns:
            Tuple[bool, bool]: Whether it is quarterly, then whether it is published (the higher, the better).
        """
        self.logger.debug("Rank two values of one period.")
        return value.granularity == Granularity.QUARTER, not value.estimate

    ############################
    # Publicly Exposed Methods #
    ############################

    async def values(self, area: MarketArea, label: SynergyLabel) -> List[ShareValue]:
        """Read the shares of a label in an area.

        Args:
            area (MarketArea): The area.
            label (SynergyLabel): The label.

        Returns:
            List[ShareValue]: One share per period, oldest first.

        Raises:
            DatabaseError: If the shares cannot be read.
        """
        self.logger.info("Read the shares of a label in an area (area=%s, label=%s).", area, label)
        shares = await self.market.shares(self.SEGMENT, area, ShareMetric.REVENUE, ShareSource.SYNERGY)
        best: Dict[date, ShareValue] = {}
        for value in (share for share in shares if share.label == label.value):
            kept = best.get(value.period)
            if kept is None or self._rank(value) > self._rank(kept):
                best[value.period] = value
        values = [best[period] for period in sorted(best)]
        self.logger.debug("%d Synergy shares of %s in %s.", len(values), label.value, area.value)
        return values
