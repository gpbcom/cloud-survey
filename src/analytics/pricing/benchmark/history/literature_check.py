from __future__ import annotations

# Standard Library Imports.
from datetime import date
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Tuple

# First Party Imports.
from analytics.pricing.evolution.price_evolution import PriceEvolution
from models.pricing.benchmark.config.literature_figure import LiteratureFigure
from models.pricing.benchmark.results.history_check import HistoryCheck
from models.pricing.benchmark.results.history_point import HistoryPoint
from models.pricing.enums import BenchmarkSource, BenchmarkStatus, PriceLineMode
from models.pricing.evolution.evolution_config import EvolutionConfig
from models.pricing.evolution.price_evolution_query import PriceEvolutionQuery
from models.pricing.evolution.results.price_evolution_line import PriceEvolutionLine
from storage.repositories.pricing.price_benchmark_queries import PriceBenchmarkQueries
from storage.storage import Storage


class LiteratureCheck:
    """Compare the yearly price changes of the studies with the stored like-for-like line of the same service.

    Attributes:
        SOURCE (ClassVar[BenchmarkSource]): The source.
        UNIT (ClassVar[str]): The unit of the values.
        MIN_MONTHS (ClassVar[int]): The fewest months a yearly change is measured over.
        MODES (ClassVar[List[PriceLineMode]]): The stored lines compared: the same items chained, and the median
            of the month's mix.
        HUNDRED (ClassVar[Decimal]): Percent.
        PLACES (ClassVar[Decimal]): The rounding of the changes.
        storage (Storage): The open storage.
        queries (PriceBenchmarkQueries): Finds the service of a study.
        evolution (EvolutionConfig): The scope of the price evolution lines.
        logger (Logger): The check logger.

    Notes:
        - The stored lines are those of the Prices view (`PriceEvolution`), archived and live prices together: the
          like-for-like line (the same items chained from month to month) and the median line (the month's mix).
        - The yearly change is `(last / first) ^ (12 / months) - 1` over the years both cover. When they share no
          year, the stored line's change over its whole span is given, and the report says so.
        - The difference is in percentage points.
    """

    SOURCE: ClassVar[BenchmarkSource] = BenchmarkSource.LITERATURE
    UNIT: ClassVar[str] = "% a year"
    MIN_MONTHS: ClassVar[int] = 12
    MODES: ClassVar[List[PriceLineMode]] = [PriceLineMode.LIKE_FOR_LIKE, PriceLineMode.MEDIAN]
    HUNDRED: ClassVar[Decimal] = Decimal(100)
    PLACES: ClassVar[Decimal] = Decimal("0.01")

    def __init__(
        self,
        storage: Storage,
        queries: PriceBenchmarkQueries,
        evolution: EvolutionConfig,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the check.

        Args:
            storage (Storage): The open storage.
            queries (PriceBenchmarkQueries): Finds the service of a study.
            evolution (EvolutionConfig): The scope of the price evolution lines.
            logger (Optional[Logger]): The check logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.storage = storage
        self.queries = queries
        self.evolution = evolution

    ############################
    # Internal Helpers Methods #
    ############################

    def _yearly(self, points: List[Tuple[date, float]]) -> Optional[Decimal]:
        """Measure the yearly change of a line.

        Args:
            points (List[Tuple[date, float]]): Its monthly values, oldest first.

        Returns:
            Optional[Decimal]: The change in percent a year, `None` over fewer than `MIN_MONTHS` months.
        """
        if len(points) < 2 or points[0][1] <= 0:
            self.logger.debug("No yearly change over %d points.", len(points))
            return None
        (first, start), (last, end) = points[0], points[-1]
        months = (last.year - first.year) * 12 + last.month - first.month
        if months < self.MIN_MONTHS:
            self.logger.debug("No yearly change over %d months (fewer than %d).", months, self.MIN_MONTHS)
            return None
        change = (end / start) ** (12 / months) - 1
        return (Decimal(str(change)) * self.HUNDRED).quantize(self.PLACES)

    def _skipped(self, figure: LiteratureFigure, reason: str) -> HistoryCheck:
        """Report a study that could not be compared.

        Args:
            figure (LiteratureFigure): The study.
            reason (str): Why.

        Returns:
            HistoryCheck: The skipped check.
        """
        self.logger.warning("The study %s is not compared: %s.", figure.reference, reason)
        return HistoryCheck(
            source=self.SOURCE,
            key=figure.reference,
            title=figure.title,
            unit=self.UNIT,
            status=BenchmarkStatus.SKIPPED,
            reason=reason,
        )

    def _point(self, figure: LiteratureFigure, line: PriceEvolutionLine, mode: PriceLineMode) -> HistoryPoint:
        """Measure a stored line's yearly change against a study's.

        Args:
            figure (LiteratureFigure): The study.
            line (PriceEvolutionLine): The stored line.
            mode (PriceLineMode): How the line is drawn.

        Returns:
            HistoryPoint: The study's change and the line's over the years both cover (its whole span when none).
        """
        window = [point for point in line.points if figure.start_year <= point[0].year <= figure.end_year]
        overlap = self._yearly(window)
        ours = overlap if overlap is not None else self._yearly(line.points)
        first, last = line.points[0][0].year, line.points[-1][0].year
        span = f"{figure.start_year}-{figure.end_year}" if overlap is not None else f"{first}-{last}"
        difference = (ours - figure.annual_change_pct).quantize(self.PLACES) if ours is not None else None
        self.logger.info(
            "Study %s: %s %% a year, stored %s line %s %% a year over %s.",
            figure.reference,
            figure.annual_change_pct,
            mode.value,
            ours,
            span,
        )
        return HistoryPoint(
            label=f"{span} {mode.value}", reference=figure.annual_change_pct, ours=ours, difference=difference
        )

    async def _line(self, product: int, mode: PriceLineMode) -> Optional[PriceEvolutionLine]:
        """Draw the stored line of a service.

        Args:
            product (int): The service.
            mode (PriceLineMode): Like-for-like (the same items chained) or median (the mix of the month).

        Returns:
            Optional[PriceEvolutionLine]: Its line, `None` when it has fewer than two months.

        Raises:
            StorageError: If the stored prices cannot be read.
        """
        result = await PriceEvolution(self.storage, self.evolution).run(
            PriceEvolutionQuery(product_ids=[product], mode=mode)
        )
        line = next((line for line in result.lines if line.product_id == product and not line.equivalent), None)
        if line is None or len(line.points) < 2:
            self.logger.warning("Service %d has no %s line of two months or more.", product, mode.value)
            return None
        self.logger.debug("Service %d %s line: %d months.", product, mode.value, len(line.points))
        return line

    async def _check(self, figure: LiteratureFigure) -> HistoryCheck:
        """Compare a study's yearly change with the stored lines of its service.

        Args:
            figure (LiteratureFigure): The study.

        Returns:
            HistoryCheck: The study's change and the stored like-for-like and median lines' changes.

        Raises:
            StorageError: If the stored prices cannot be read.
        """
        self.logger.info(
            "Comparing the study %s (%s %% a year, %d-%d) with the stored %s lines.",
            figure.reference,
            figure.annual_change_pct,
            figure.start_year,
            figure.end_year,
            figure.product,
        )
        product = await self.queries.product(figure.provider.value, figure.product)
        if product is None:
            return self._skipped(figure, f"no {figure.product} service in the catalogue")
        lines = [(mode, await self._line(product, mode)) for mode in self.MODES]
        drawn = [(mode, line) for mode, line in lines if line is not None]
        if not drawn:
            return self._skipped(figure, f"no price line of {figure.product}")
        first = min(line.points[0][0] for _, line in drawn)
        last = max(line.points[-1][0] for _, line in drawn)
        notes = [f"The stored lines of {figure.product} cover {first:%Y-%m} to {last:%Y-%m}."]
        self.logger.debug("Stored lines of %s: %s to %s.", figure.product, first, last)
        if last.year < figure.start_year or first.year > figure.end_year:
            self.logger.warning(
                "The stored lines of %s share no year with the study %s.", figure.product, figure.reference
            )
            notes.append("They share no year with the study: their change over their whole span is given instead.")
        notes.append(
            "The like-for-like line follows the same instances, whose list prices seldom change: the studies' hedonic "
            "indexes fall mostly through newer, cheaper generations, which the median line (the mix) shows better."
        )
        return HistoryCheck(
            source=self.SOURCE,
            key=figure.reference,
            title=figure.title,
            unit=self.UNIT,
            first=first,
            last=last,
            points=[self._point(figure, line, mode) for mode, line in drawn],
            notes=notes,
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    async def check(self, figures: List[LiteratureFigure]) -> List[HistoryCheck]:
        """Compare every study's yearly change with the stored line of its service.

        Args:
            figures (List[LiteratureFigure]): The studies.

        Returns:
            List[HistoryCheck]: One check per study.

        Raises:
            StorageError: If the stored prices cannot be read.
        """
        if not figures:
            self.logger.debug("No study configured.")
        return [await self._check(figure) for figure in figures]
