from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from logging import Logger, getLogger
from typing import Dict, List, Optional, Tuple

# First Party Imports.
from models.cloud.enums import PriceUnit
from models.pricing.evolution.unit_duration import UnitDuration


class UnitConverter:
    """Convert the prices of a unit over time into another unit of its family (a monthly price into an hourly one).

    Attributes:
        durations (Dict[PriceUnit, UnitDuration]): The time each unit over time stands for, and its family.
        logger (Logger): The converter logger.

    Notes:
        A price per unit `a` is a price per unit `b` of the same family times `hours(b) / hours(a)`. A unit without
        duration converts to no other (a request, a token).
    """

    def __init__(self, durations: Dict[PriceUnit, UnitDuration], logger: Optional[Logger] = None) -> None:
        """Initialize the converter.

        Args:
            durations (Dict[PriceUnit, UnitDuration]): The time each unit over time stands for, and its family.
            logger (Optional[Logger]): The converter logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.durations = durations
        self.logger.debug("Unit converter ready: %d units over time.", len(durations))

    ############################
    # Publicly Exposed Methods #
    ############################

    def family(self, unit: str) -> Optional[str]:
        """Get the family of a unit over time, the units of a family converting into each other.

        Args:
            unit (str): The unit.

        Returns:
            Optional[str]: Its family, `None` for a unit converted to no other.
        """
        duration = self.durations.get(PriceUnit(unit)) if unit in PriceUnit else None
        return None if duration is None else duration.family

    def conversions(self, unit: str) -> List[Tuple[str, Decimal]]:
        """Get the units read for a unit compared, and the units compared in one of each.

        Args:
            unit (str): The unit compared.

        Returns:
            List[Tuple[str, Decimal]]: Each unit read (the unit compared first) and its factor: a price per unit read
                times the factor is a price per unit compared (a monthly price times 1/730 is an hourly price).
        """
        target = self.durations.get(PriceUnit(unit)) if unit in PriceUnit else None
        if target is None:
            self.logger.debug("The unit %s converts to no other.", unit)
            return [(unit, Decimal(1))]
        conversions = [(unit, Decimal(1))]
        for other, duration in self.durations.items():
            if other.value != unit and duration.family == target.family:
                conversions.append((other.value, Decimal(str(target.hours)) / Decimal(str(duration.hours))))
        self.logger.debug("Units read for %s: %s.", unit, ", ".join(name for name, _ in conversions))
        return conversions
