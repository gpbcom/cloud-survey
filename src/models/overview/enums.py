from __future__ import annotations

# Standard Library Imports.
from enum import StrEnum, unique


@unique
class FindingTone(StrEnum):
    """Enums representing how a finding of an analysis overview reads.

    Attributes:
        NEUTRAL (str): A plain fact.
        POSITIVE (str): A result supporting the hypothesis (a significant effect, a leader).
        WARNING (str): A caveat, a weak or missing result.
    """

    NEUTRAL = "neutral"
    POSITIVE = "positive"
    WARNING = "warning"
