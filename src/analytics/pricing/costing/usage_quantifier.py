from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, Optional, Tuple

# First Party Imports.
from models.cloud.enums import PriceUnit, UsageDriver
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.cloud.prices.profiles.usage_item import UsageItem
from models.pricing.assumptions.billing_rule import BillingRule
from models.pricing.evolution.unit_duration import UnitDuration

type BilledQuantity = Tuple[Decimal, str]


class UsageQuantifier:
    """Turn the driver of an item of a usage profile into the quantity billed a month, in the item's unit.

    Attributes:
        SIZES (ClassVar[Dict[str, str]]): The minimum of an item sizing one instance in each unit family (a vCPU-hour
            is billed per vCPU, a GiB-second per GiB of memory).
        durations (Dict[PriceUnit, UnitDuration]): The hours each unit over time stands for, and its family.
        logger (Logger): The quantifier logger.

    Notes:
        - fixed: the quantity as written, times `scale`.
        - instances: count × scale × active days × the time billed a day, a day's run (`hours_per_day` × `uptime`)
          rounded up by the provider's billing rule (an always-on instance is billed 24 hours a day).
        - runs: count × scale runs a month, each `run_minutes` long rounded up by the billing rule.
        - users: users × rate × active days, the rate being the item's, else `requests_per_user_day` (a request
          item), else `egress_gib_per_user` spread over the active days (a GiB item).
        - storage: the GiB stored × scale, grown by `storage_growth` each month since the start.
        - The hours of the time drivers are converted into the item's unit (a month is 730 hours): an item whose unit
          is no time (a request) keeps its fixed quantity, and says so.
    """

    SIZES: ClassVar[Dict[str, str]] = {"vcpu": "vcpu", "gib": "memory_gib"}

    def __init__(self, durations: Dict[PriceUnit, UnitDuration], logger: Optional[Logger] = None) -> None:
        """Initialize the quantifier.

        Args:
            durations (Dict[PriceUnit, UnitDuration]): The hours each unit over time stands for, and its family.
            logger (Optional[Logger]): The quantifier logger.
        """
        self.durations = durations
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _decimal(self, value: float) -> Decimal:
        """Convert an assumption into a decimal.

        Args:
            value (float): The assumption.

        Returns:
            Decimal: The decimal (its text, so that 0.1 stays 0.1).
        """
        return Decimal(str(value))

    def _from_hours(self, item: UsageItem, hours: Decimal, scale: Decimal) -> BilledQuantity:
        """Convert the hours billed of a time driver into the item's unit.

        Args:
            item (UsageItem): The item.
            hours (Decimal): The hours billed a month (of one instance size).
            scale (Decimal): The scale assumption, for the fallback.

        Returns:
            BilledQuantity: The quantity in the item's unit, and a note when the unit is no time.
        """
        duration = self.durations.get(item.unit)
        if duration is None:
            note = f"{item.label}: the unit {item.unit.value} is no time, its fixed quantity is billed."
            self.logger.warning("%s", note)
            return item.quantity * scale, note
        size = item.minimums.get(self.SIZES.get(duration.family, ""), Decimal(1))
        return hours * size / self._decimal(duration.hours), ""

    def _from_storage(self, item: UsageItem, gib_months: Decimal, scale: Decimal) -> BilledQuantity:
        """Convert the GiB-months stored into the item's unit.

        Args:
            item (UsageItem): The item.
            gib_months (Decimal): The GiB stored over the month.
            scale (Decimal): The scale assumption, for the fallback.

        Returns:
            BilledQuantity: The quantity in the item's unit, and a note when the unit is no storage over time.
        """
        duration = self.durations.get(item.unit)
        month = self.durations.get(PriceUnit.GIB_MONTH)
        if item.unit == PriceUnit.GIB_MONTH or duration is None or month is None or duration.family != month.family:
            if item.unit not in (PriceUnit.GIB_MONTH, PriceUnit.GIB):
                note = f"{item.label}: the unit {item.unit.value} is no storage, its fixed quantity is billed."
                self.logger.warning("%s", note)
                return item.quantity * scale, note
            return gib_months, ""
        return gib_months * self._decimal(month.hours) / self._decimal(duration.hours), ""

    ############################
    # Publicly Exposed Methods #
    ############################

    def billed(
        self, item: UsageItem, assumptions: UsageAssumptions, rule: BillingRule, month: int = 0
    ) -> BilledQuantity:
        """Get the quantity of an item billed in a month.

        Args:
            item (UsageItem): The item.
            assumptions (UsageAssumptions): Its assumptions, layered.
            rule (BillingRule): How its provider bills the time of a run.
            month (int): The months since the workload started (the storage grows), 0 the first.

        Returns:
            BilledQuantity: The quantity billed, in the item's unit, and a note when an assumption cannot apply.
        """
        scale = self._decimal(assumptions.value("scale"))
        usage = item.usage
        if usage is None:
            self.logger.debug("%s billed as written: %s %s × %s.", item.label, item.quantity, item.unit.value, scale)
            return item.quantity * scale, ""
        self.logger.debug("%s billed from its %s driver (month %d).", item.label, usage.driver.value, month)
        days = self._decimal(assumptions.value("active_days"))
        count = usage.count if usage.count is not None else Decimal(1)
        match usage.driver:
            case UsageDriver.INSTANCES:
                run = assumptions.value("hours_per_day") * assumptions.value("uptime") * 3600
                billed = self._decimal(rule.billed_seconds(run)) if run > 0 else Decimal(0)
                return self._from_hours(item, count * scale * days * billed / 3600, scale)
            case UsageDriver.RUNS:
                billed = self._decimal(rule.billed_seconds(assumptions.value("run_minutes") * 60))
                return self._from_hours(item, count * scale * billed / 3600, scale)
            case UsageDriver.USERS:
                users = usage.count if usage.count is not None else self._decimal(assumptions.value("users"))
                rate = usage.rate
                if rate is None and item.unit == PriceUnit.REQUEST:
                    rate = self._decimal(assumptions.value("requests_per_user_day"))
                if rate is None and item.unit == PriceUnit.GIB and days > 0:
                    rate = self._decimal(assumptions.value("egress_gib_per_user")) / days
                if rate is None:
                    self.logger.warning(
                        "%s: no rate a user for the unit %s, nothing billed.", item.label, item.unit.value
                    )
                return users * (rate or Decimal(0)) * days, "" if rate is not None else f"{item.label}: no rate."
            case UsageDriver.STORAGE:
                stored = usage.count if usage.count is not None else item.quantity
                growth = self._decimal(1 + assumptions.value("storage_growth")) ** max(month, 0)
                return self._from_storage(item, stored * scale * growth, scale)
            case _:
                return item.quantity * scale, ""
