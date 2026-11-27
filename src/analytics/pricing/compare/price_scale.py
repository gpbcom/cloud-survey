from __future__ import annotations

# Standard Library Imports.
import statistics
from datetime import date
from logging import Logger, getLogger
from typing import Dict, List, Optional, Sequence, Tuple

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.compare.compare_line import CompareLine
from models.pricing.enums import RegionAggregate

type Points = List[Tuple[date, float]]


class PriceScale:
    """Put the compared prices on one scale: the regions of a provider made one value, or a reference at 100.

    Attributes:
        logger (Logger): The scale logger.

    Notes:
        - An aggregate takes, each month, the median, cheapest, mean or dearest of the provider's regions priced
          that month (by region keeps a line per region).
        - The reference index divides each line by the reference provider's line of the same month (its aggregate,
          or the mean of its regions), times 100: 100 is on par, 120 is 20 % dearer, 80 is 20 % cheaper. A month the
          reference has no price is left out.
    """

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the scale.

        Args:
            logger (Optional[Logger]): The scale logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Publicly Exposed Methods #
    ############################

    def combine(self, values: Sequence[float], how: RegionAggregate) -> float:
        """Make one value of the values of a month.

        Args:
            values (Sequence[float]): The values of the regions.
            how (RegionAggregate): How they make one value.

        Returns:
            float: The value.
        """
        match how:
            case RegionAggregate.CHEAPEST:
                return min(values)
            case RegionAggregate.DEAREST:
                return max(values)
            case RegionAggregate.MEAN:
                return statistics.fmean(values)
            case _:
                return statistics.median(values)

    def aggregate(self, lines: Sequence[CompareLine], how: RegionAggregate) -> List[CompareLine]:
        """Make one line per provider of the lines of its regions.

        Args:
            lines (Sequence[CompareLine]): The lines, one per provider and region.
            how (RegionAggregate): How the regions make one value, `BY_REGION` for no aggregate.

        Returns:
            List[CompareLine]: One line per provider (the lines unchanged by region), in the order of the providers.
        """
        if how == RegionAggregate.BY_REGION:
            return list(lines)
        grouped: Dict[CloudProvider, List[CompareLine]] = {}
        for line in lines:
            grouped.setdefault(line.provider, []).append(line)
        merged: List[CompareLine] = []
        for provider, regional in grouped.items():
            months: Dict[date, List[float]] = {}
            for line in regional:
                for month, value in line.points:
                    months.setdefault(month, []).append(value)
            regions = [line.region for line in regional if line.region]
            note = regional[0].note
            if len(regions) > 1:
                note = f"{how.value} of {len(regions)} regions ({', '.join(regions[:6])}) · {note}"
            merged.append(
                regional[0].model_copy(
                    update={
                        "key": provider.value,
                        "region": None,
                        "points": [(month, self.combine(values, how)) for month, values in sorted(months.items())],
                        "note": note[:600],
                    }
                )
            )
        self.logger.debug("%d lines made %d provider lines (%s).", len(lines), len(merged), how.value)
        return merged

    def reference(self, lines: Sequence[CompareLine], provider: CloudProvider) -> List[CompareLine]:
        """Index the lines on a reference provider, 100 its price of each month.

        Args:
            lines (Sequence[CompareLine]): The lines (absolute prices).
            provider (CloudProvider): The reference provider.

        Returns:
            List[CompareLine]: The lines indexed, empty when the reference has no line.
        """
        reference = [line for line in lines if line.provider == provider]
        if not reference:
            self.logger.warning("The reference provider %s has no line: nothing to index.", provider.value)
            return []
        base: Dict[date, List[float]] = {}
        for line in reference:
            for month, value in line.points:
                base.setdefault(month, []).append(value)
        means = {month: statistics.fmean(values) for month, values in base.items() if statistics.fmean(values) > 0}
        self.logger.info("Indexing %d lines on %s (%d months of reference).", len(lines), provider.value, len(means))
        indexed = [
            line.model_copy(
                update={
                    "points": [(month, value / means[month] * 100) for month, value in line.points if month in means]
                }
            )
            for line in lines
        ]
        self.logger.debug("%d lines indexed on %s.", len(indexed), provider.value)
        return indexed

    def latest(self, line: CompareLine) -> Optional[float]:
        """Get the latest value of a line.

        Args:
            line (CompareLine): The line.

        Returns:
            Optional[float]: Its latest value, `None` for a line without point.
        """
        return line.points[-1][1] if line.points else None
