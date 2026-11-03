from __future__ import annotations

# Standard Library Imports.
import csv
import io
from calendar import monthrange
from datetime import date
from decimal import Decimal, InvalidOperation
from itertools import pairwise
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# First Party Imports.
from analytics.pricing.benchmark.reference_fetcher import ReferenceFetcher
from analytics.pricing.exception import BenchmarkSourceError
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig
from models.pricing.benchmark.config.reference_source_config import ReferenceSourceConfig
from models.pricing.benchmark.config.storage_series_map import StorageSeriesMap
from models.pricing.benchmark.results.history_check import HistoryCheck
from models.pricing.benchmark.results.history_point import HistoryPoint
from models.pricing.enums import BenchmarkSource, BenchmarkStatus
from storage.repositories.pricing.internals.benchmark.storage_series_parameters import StorageSeriesParameters
from storage.repositories.pricing.price_benchmark_queries import PriceBenchmarkQueries


class StorageSeriesCheck:
    """Compare the stored object storage prices over time with the datahub series (2006 onwards).

    Attributes:
        SOURCE (ClassVar[BenchmarkSource]): The source.
        UNIT (ClassVar[str]): The unit of the values.
        WINDOW (ClassVar[int]): The months around a price cut searched for it in the stored history.
        HUNDRED (ClassVar[Decimal]): Percent.
        PLACES (ClassVar[Decimal]): The rounding of the differences.
        fetcher (ReferenceFetcher): Downloads the series.
        queries (PriceBenchmarkQueries): Reads the stored series.
        config (BenchmarkConfig): The series and their stored prices, and the close tolerance.
        logger (Logger): The check logger.

    Notes:
        - Each datahub value (a month and a price per GB-month) is compared with the stored median price of the
          same item at that month's end, live, archived price list and archived page prices together.
        - A price cut of the series is looked for in the stored history within `WINDOW` months: the first month the
          stored price is within the close tolerance of the new price tells how early or late the history has it.
    """

    SOURCE: ClassVar[BenchmarkSource] = BenchmarkSource.STORAGE_SERIES
    UNIT: ClassVar[str] = "USD per GB-month"
    WINDOW: ClassVar[int] = 12
    HUNDRED: ClassVar[Decimal] = Decimal(100)
    PLACES: ClassVar[Decimal] = Decimal("0.01")

    def __init__(
        self,
        fetcher: ReferenceFetcher,
        queries: PriceBenchmarkQueries,
        config: BenchmarkConfig,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the check.

        Args:
            fetcher (ReferenceFetcher): Downloads the series.
            queries (PriceBenchmarkQueries): Reads the stored series.
            config (BenchmarkConfig): The series and their stored prices.
            logger (Optional[Logger]): The check logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.fetcher = fetcher
        self.queries = queries
        self.config = config

    ############################
    # Internal Helpers Methods #
    ############################

    def _series(self, text: str) -> Dict[str, List[Tuple[date, Decimal]]]:
        """Read the datahub file.

        Args:
            text (str): The CSV (`date,provider,service,price_per_gb_usd`, dates as `YYYY-MM`).

        Returns:
            Dict[str, List[Tuple[date, Decimal]]]: Each series' month ends and prices, by `<provider>/<service>`,
                oldest first.

        Raises:
            BenchmarkSourceError: If a column is missing.
        """
        reader = csv.DictReader(io.StringIO(text))
        wanted = {"date", "provider", "service", "price_per_gb_usd"}
        if not wanted <= set(reader.fieldnames or []):
            self.logger.error("The datahub storage series lacks the columns %s.", ", ".join(sorted(wanted)))
            raise BenchmarkSourceError(self.SOURCE.value, "the file lacks a column")
        series: Dict[str, List[Tuple[date, Decimal]]] = {}
        for row in reader:
            try:
                year, month = (int(part) for part in row["date"][:7].split("-"))
                point = (date(year, month, monthrange(year, month)[1]), Decimal(row["price_per_gb_usd"]))
            except ValueError, InvalidOperation:
                self.logger.warning("A datahub storage row is malformed and left out: %s", row)
                continue
            series.setdefault(f"{row['provider']}/{row['service']}", []).append(point)
        for points in series.values():
            points.sort()
        if not series:
            self.logger.warning("The datahub storage file has no rows.")
        for key, points in sorted(series.items()):
            self.logger.debug(
                "Datahub series %s: %d values from %s to %s.", key, len(points), points[0][0], points[-1][0]
            )
        return series

    def _months(self, start: date, end: date) -> int:
        """Count the months from one month end to another.

        Args:
            start (date): The first month end.
            end (date): The second.

        Returns:
            int: The months between them, negative when the second is earlier.
        """
        return (end.year - start.year) * 12 + end.month - start.month

    def _cuts(self, points: List[Tuple[date, Decimal]], ours: Dict[date, Decimal]) -> List[str]:
        """Find each price cut of a series in the stored history.

        Args:
            points (List[Tuple[date, Decimal]]): The series, oldest first.
            ours (Dict[date, Decimal]): The stored price at each month end.

        Returns:
            List[str]: One sentence per cut: when the stored history has the new price, or that it has not.
        """
        notes: List[str] = []
        for (_, before), (month, after) in pairwise(points):
            if after >= before:
                continue
            near = [
                stored_month
                for stored_month, price in sorted(ours.items())
                if abs(self._months(month, stored_month)) <= self.WINDOW
                and abs(price - after) / after * self.HUNDRED <= self.config.close_pct
            ]
            self.logger.debug("Looking for the cut to %s USD of %s in the stored history.", after, month)
            if near:
                lag = self._months(month, near[0])
                if abs(lag) > 2:
                    self.logger.warning("The cut to %s USD of %s is stored %+d months off.", after, month, lag)
                notes.append(f"Cut to {after} USD in {month:%Y-%m}: stored from {near[0]:%Y-%m} ({lag:+d} months).")
            else:
                self.logger.warning("The cut to %s USD of %s is not in the stored history within a year.", after, month)
                notes.append(f"Cut to {after} USD in {month:%Y-%m}: not in the stored history within a year.")
        return notes

    async def _check(self, series: StorageSeriesMap, points: List[Tuple[date, Decimal]]) -> HistoryCheck:
        """Compare a series with its stored prices.

        Args:
            series (StorageSeriesMap): The series and its stored prices.
            points (List[Tuple[date, Decimal]]): Its datahub values, oldest first.

        Returns:
            HistoryCheck: Each datahub value and the stored one, and the price cuts.

        Raises:
            StorageError: If the stored prices cannot be read.
        """
        parameters = StorageSeriesParameters(
            provider=series.provider.value,
            services=list(series.services),
            regions=list(series.regions),
            units=[unit.value for unit in series.units],
            pattern=series.pattern,
            since=points[0][0].replace(day=1),
            until=date.today(),
        )
        self.logger.debug(
            "Reading the stored %s series: services %s, regions %s, units %s, from %s.",
            series.key,
            series.services,
            series.regions,
            parameters["units"],
            parameters["since"],
        )
        ours = dict(await self.queries.storage_series(parameters))
        if not ours:
            self.logger.warning("No stored price of the %s series: check its services and pattern.", series.key)
        compared: List[HistoryPoint] = []
        for month, price in points:
            stored = ours.get(month)
            difference = ((stored - price) / price * self.HUNDRED).quantize(self.PLACES) if stored else None
            compared.append(HistoryPoint(label=f"{month:%Y-%m}", reference=price, ours=stored, difference=difference))
        months = sorted(ours)
        unstored = [point.label for point in compared if point.ours is None]
        if unstored:
            self.logger.info("%s: no stored price in %s.", series.key, ", ".join(unstored))
        far = [
            point.label
            for point in compared
            if point.difference is not None and abs(point.difference) > self.config.close_pct
        ]
        if far:
            self.logger.warning("%s: the stored price is far from datahub in %s.", series.key, ", ".join(far))
        self.logger.info(
            "Storage series %s: %d datahub values, %d stored months.", series.key, len(points), len(months)
        )
        return HistoryCheck(
            source=self.SOURCE,
            key=series.key,
            title=series.title,
            unit=self.UNIT,
            first=months[0] if months else None,
            last=months[-1] if months else None,
            points=compared,
            notes=self._cuts(points, ours),
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    async def check(self, source: ReferenceSourceConfig) -> List[HistoryCheck]:
        """Compare every configured series with its stored prices.

        Args:
            source (ReferenceSourceConfig): The datahub source (its CSV URL).

        Returns:
            List[HistoryCheck]: One check per series, skipped when datahub has no such series.

        Raises:
            BenchmarkSourceError: If the file cannot be read or understood.
            StorageError: If the stored prices cannot be read.
        """
        url = source.urls.get("csv")
        if url is None:
            self.logger.error("The datahub storage source has no csv URL.")
            raise BenchmarkSourceError(self.SOURCE.value, "the csv URL is not configured")
        self.logger.info("Reading the datahub storage series.")
        series = self._series(await self.fetcher.text(url))
        checks: List[HistoryCheck] = []
        for wanted in self.config.storage_series:
            points = series.get(wanted.key)
            if not points:
                self.logger.warning("The datahub file has no %s series.", wanted.key)
                checks.append(
                    HistoryCheck(
                        source=self.SOURCE,
                        key=wanted.key,
                        title=wanted.title,
                        unit=self.UNIT,
                        status=BenchmarkStatus.SKIPPED,
                        reason="the datahub file has no such series",
                    )
                )
                continue
            checks.append(await self._check(wanted, points))
        return checks
