from __future__ import annotations

# Standard Library Imports.
from enum import StrEnum


class ChartKind(StrEnum):
    """Enums representing how a chart published as an image draws its figures.

    Attributes:
        TREND (str): A line per player over a time axis, on a share axis.
        BARS (str): A horizontal bar per player, on a share axis, or on a revenue axis with the market size.
        BUBBLES (str): A bubble per player, centred on its share.
        PIE (str): A wedge per player.
        MARKET_LINE (str): A line of the market size over a time axis.
    """

    TREND = "trend"
    BARS = "bars"
    BUBBLES = "bubbles"
    PIE = "pie"
    MARKET_LINE = "market-line"
