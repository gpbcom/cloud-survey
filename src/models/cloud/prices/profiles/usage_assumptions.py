from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, field_validator

# First Party Imports.
from models.cloud.prices.exception import (
    InvalidActiveDaysError,
    InvalidEgressPerUserError,
    InvalidHoursPerDayError,
    InvalidOfficeHoursError,
    InvalidRequestsPerUserError,
    InvalidRunMinutesError,
    InvalidScaleError,
    InvalidStorageGrowthError,
    InvalidUptimeError,
    InvalidUsersError,
    InvalidWorkloadFlagError,
    PriceCheckError,
)
from models.cloud.prices.price_field_check import PriceFieldCheck, RawValue


class UsageAssumptions(BaseModel):
    """The usage assumptions turning the drivers of a usage profile's items into billed quantities.

    Attributes:
        CHECK (ClassVar[PriceFieldCheck]): The checks of the raw fields (each field raises its own error).
        DEFAULTS (ClassVar[Dict[str, float]]): The value of each assumption no level sets.
        hours_per_day (Optional[float]): The hours a day an instance runs (24 always on).
        active_days (Optional[float]): The days a month it runs (730 / 24 every day: the 730 hours providers bill a
            month).
        uptime (Optional[float]): The share of those hours it actually runs (1 always).
        scale (Optional[float]): The factor multiplying the instance counts and the fixed quantities (a company
            stage grows them).
        users (Optional[float]): The active users of the workload (the count of the items driven by users without
            their own count).
        requests_per_user_day (Optional[float]): The requests a user makes a day (the rate of the request items
            without their own rate).
        egress_gib_per_user (Optional[float]): The GiB sent to a user a month (the rate of the egress items without
            their own rate).
        storage_growth (Optional[float]): The share the data stored grows each month (0.03 is 3 %).
        run_minutes (Optional[float]): The length of a run of a job driven by runs, in minutes (rounded up to the
            billing increment).
        interruptible (Optional[bool]): Whether the instances may be stopped by the provider at short notice (a
            batch job, a stateless worker): spot and preemptible capacity may serve them (lever `spot`).
        scheduled (Optional[bool]): Whether the instances may be stopped outside office hours (a development or
            test environment): they then run the office hours only (lever `schedule`).
        office_hours_per_day (Optional[float]): The hours a day a scheduled instance runs (10 by default).
        office_days (Optional[float]): The days a month a scheduled instance runs (21.7 by default: 5 days a week).
        own_licences (Optional[bool]): Whether the company owns the licences of the operating systems and databases
            it runs (Windows Server, SQL Server): bring-your-own-licence prices and Azure Hybrid Benefit may serve
            it (lever `byol`), the licence itself not priced.

    Notes:
        - The assumptions are layered: the global defaults, then those of the company stage, of the use-case profile
          and of the item, each overriding the one before (`over`). `None` keeps the value of the level below.
        - An assumption no level sets takes its `DEFAULTS` value.
    """

    CHECK: ClassVar[PriceFieldCheck] = PriceFieldCheck()
    DEFAULTS: ClassVar[Dict[str, float]] = {
        "hours_per_day": 24.0,
        "active_days": 730 / 24,
        "uptime": 1.0,
        "scale": 1.0,
        "users": 0.0,
        "requests_per_user_day": 0.0,
        "egress_gib_per_user": 0.0,
        "storage_growth": 0.0,
        "run_minutes": 60.0,
        "interruptible": 0.0,
        "scheduled": 0.0,
        "office_hours_per_day": 10.0,
        "office_days": 21.7,
        "own_licences": 0.0,
    }

    model_config = ConfigDict(frozen=True, extra="forbid")

    hours_per_day: Optional[float] = Field(default=None, description="The hours a day an instance runs.")
    active_days: Optional[float] = Field(default=None, description="The days a month it runs.")
    uptime: Optional[float] = Field(default=None, description="The share of those hours it runs.")
    scale: Optional[float] = Field(default=None, description="The factor multiplying the instance counts.")
    users: Optional[float] = Field(default=None, description="The active users.")
    requests_per_user_day: Optional[float] = Field(default=None, description="The requests a user makes a day.")
    egress_gib_per_user: Optional[float] = Field(default=None, description="The GiB sent to a user a month.")
    storage_growth: Optional[float] = Field(default=None, description="The share the data stored grows a month.")
    run_minutes: Optional[float] = Field(default=None, description="The length of a run of a job.")
    interruptible: Optional[bool] = Field(default=None, description="Whether spot capacity may serve it.")
    scheduled: Optional[bool] = Field(default=None, description="Whether it may stop outside office hours.")
    office_hours_per_day: Optional[float] = Field(default=None, description="The hours a day a scheduled one runs.")
    office_days: Optional[float] = Field(default=None, description="The days a month a scheduled one runs.")
    own_licences: Optional[bool] = Field(default=None, description="Whether it owns its Windows and SQL licences.")

    @field_validator("hours_per_day", mode="before")
    def validate_hours_per_day(cls, value: RawValue) -> RawValue:
        """Validate the raw hours a day: a number of hours from 0 to 24, or nothing.

        Args:
            value (RawValue): The raw hours a day.

        Returns:
            RawValue: The checked hours a day, `None` to keep the level below.

        Raises:
            InvalidHoursPerDayError: If it is not a number of hours from 0 to 24.
        """
        try:
            number = cls.CHECK.number(value, optional=True)
        except PriceCheckError as e:
            raise InvalidHoursPerDayError(e.value, e.expected) from e
        if number is not None and number > 24:
            raise InvalidHoursPerDayError(str(value), "a number of hours from 0 to 24")
        return number

    @field_validator("active_days", mode="before")
    def validate_active_days(cls, value: RawValue) -> RawValue:
        """Validate the raw days a month: a number of days from 0 to 31, or nothing.

        Args:
            value (RawValue): The raw days a month.

        Returns:
            RawValue: The checked days a month, `None` to keep the level below.

        Raises:
            InvalidActiveDaysError: If it is not a number of days from 0 to 31.
        """
        try:
            number = cls.CHECK.number(value, optional=True)
        except PriceCheckError as e:
            raise InvalidActiveDaysError(e.value, e.expected) from e
        if number is not None and number > 31:
            raise InvalidActiveDaysError(str(value), "a number of days from 0 to 31")
        return number

    @field_validator("uptime", mode="before")
    def validate_uptime(cls, value: RawValue) -> RawValue:
        """Validate the raw uptime: a share from 0 to 1, or nothing.

        Args:
            value (RawValue): The raw uptime.

        Returns:
            RawValue: The checked uptime, `None` to keep the level below.

        Raises:
            InvalidUptimeError: If it is not a share from 0 to 1.
        """
        try:
            number = cls.CHECK.number(value, optional=True)
        except PriceCheckError as e:
            raise InvalidUptimeError(e.value, e.expected) from e
        if number is not None and number > 1:
            raise InvalidUptimeError(str(value), "a share from 0 to 1")
        return number

    @field_validator("scale", mode="before")
    def validate_scale(cls, value: RawValue) -> RawValue:
        """Validate the raw scale: a factor of at least 0, or nothing.

        Args:
            value (RawValue): The raw scale.

        Returns:
            RawValue: The checked scale, `None` to keep the level below.

        Raises:
            InvalidScaleError: If it is not a factor of at least 0.
        """
        try:
            number = cls.CHECK.number(value, optional=True)
        except PriceCheckError as e:
            raise InvalidScaleError(e.value, e.expected) from e
        return number

    @field_validator("users", mode="before")
    def validate_users(cls, value: RawValue) -> RawValue:
        """Validate the raw users: a number of users of at least 0, or nothing.

        Args:
            value (RawValue): The raw users.

        Returns:
            RawValue: The checked users, `None` to keep the level below.

        Raises:
            InvalidUsersError: If it is not a number of users of at least 0.
        """
        try:
            number = cls.CHECK.number(value, optional=True)
        except PriceCheckError as e:
            raise InvalidUsersError(e.value, e.expected) from e
        return number

    @field_validator("requests_per_user_day", mode="before")
    def validate_requests_per_user_day(cls, value: RawValue) -> RawValue:
        """Validate the raw requests per user and day: a number of at least 0, or nothing.

        Args:
            value (RawValue): The raw requests per user and day.

        Returns:
            RawValue: The checked requests per user and day, `None` to keep the level below.

        Raises:
            InvalidRequestsPerUserError: If it is not a number of at least 0.
        """
        try:
            number = cls.CHECK.number(value, optional=True)
        except PriceCheckError as e:
            raise InvalidRequestsPerUserError(e.value, e.expected) from e
        return number

    @field_validator("egress_gib_per_user", mode="before")
    def validate_egress_gib_per_user(cls, value: RawValue) -> RawValue:
        """Validate the raw egress per user: a number of GiB of at least 0, or nothing.

        Args:
            value (RawValue): The raw egress per user.

        Returns:
            RawValue: The checked egress per user, `None` to keep the level below.

        Raises:
            InvalidEgressPerUserError: If it is not a number of GiB of at least 0.
        """
        try:
            number = cls.CHECK.number(value, optional=True)
        except PriceCheckError as e:
            raise InvalidEgressPerUserError(e.value, e.expected) from e
        return number

    @field_validator("storage_growth", mode="before")
    def validate_storage_growth(cls, value: RawValue) -> RawValue:
        """Validate the raw monthly storage growth: a share from 0 to 10, or nothing.

        Args:
            value (RawValue): The raw monthly storage growth.

        Returns:
            RawValue: The checked monthly storage growth, `None` to keep the level below.

        Raises:
            InvalidStorageGrowthError: If it is not a share from 0 to 10.
        """
        try:
            number = cls.CHECK.number(value, optional=True)
        except PriceCheckError as e:
            raise InvalidStorageGrowthError(e.value, e.expected) from e
        if number is not None and number > 10:
            raise InvalidStorageGrowthError(str(value), "a share from 0 to 10")
        return number

    @field_validator("run_minutes", mode="before")
    def validate_run_minutes(cls, value: RawValue) -> RawValue:
        """Validate the raw run length: a number of minutes above 0, or nothing.

        Args:
            value (RawValue): The raw run length.

        Returns:
            RawValue: The checked run length, `None` to keep the level below.

        Raises:
            InvalidRunMinutesError: If it is not a number of minutes above 0.
        """
        try:
            number = cls.CHECK.number(value, positive=True, optional=True)
        except PriceCheckError as e:
            raise InvalidRunMinutesError(e.value, e.expected) from e
        return number

    @field_validator("interruptible", "scheduled", "own_licences", mode="before")
    def validate_workload_flag(cls, value: RawValue) -> RawValue:
        """Validate a raw workload flag (interruptible, scheduled, own licences): a flag, or nothing.

        Args:
            value (RawValue): The raw flag.

        Returns:
            RawValue: The checked flag, `None` to keep the level below.

        Raises:
            InvalidWorkloadFlagError: If it is not a flag.
        """
        if value is None:
            return None
        try:
            return cls.CHECK.flag(value)
        except PriceCheckError as e:
            raise InvalidWorkloadFlagError(e.value, e.expected) from e

    @field_validator("office_hours_per_day", "office_days", mode="before")
    def validate_office_hours(cls, value: RawValue) -> RawValue:
        """Validate raw office hours (hours a day, days a month): a number from 0 to 31, or nothing.

        Args:
            value (RawValue): The raw office hours.

        Returns:
            RawValue: The checked office hours, `None` to keep the level below.

        Raises:
            InvalidOfficeHoursError: If it is not a number from 0 to 31.
        """
        try:
            number = cls.CHECK.number(value, optional=True)
        except PriceCheckError as e:
            raise InvalidOfficeHoursError(e.value, e.expected) from e
        if number is not None and number > 31:
            raise InvalidOfficeHoursError(str(value), "a number from 0 to 31")
        return number

    ############################
    # Publicly Exposed Methods #
    ############################

    def over(self, base: UsageAssumptions) -> UsageAssumptions:
        """Layer these assumptions over others: each one set here replaces the one below.

        Args:
            base (UsageAssumptions): The assumptions of the level below.

        Returns:
            UsageAssumptions: The assumptions layered.
        """
        values = base.model_dump()
        values.update({name: value for name, value in self.model_dump().items() if value is not None})
        return UsageAssumptions.model_validate(values)

    def value(self, name: str) -> float:
        """Get an assumption, its default when no level sets it.

        Args:
            name (str): The assumption (a field name).

        Returns:
            float: Its value.
        """
        found = getattr(self, name, None)
        return float(found) if found is not None else self.DEFAULTS[name]

    def flag(self, name: str) -> bool:
        """Get a workload flag, off when no level sets it.

        Args:
            name (str): The flag (`interruptible`, `scheduled` or `own_licences`).

        Returns:
            bool: Whether it is on.
        """
        return self.value(name) > 0

    def set_names(self) -> List[str]:
        """List the assumptions set at this level.

        Returns:
            List[str]: The field names whose value is not `None`.
        """
        return [name for name, value in self.model_dump().items() if value is not None]
