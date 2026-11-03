from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from logging import Logger, getLogger
from statistics import median
from typing import ClassVar, List, Optional

# First Party Imports.
from analytics.pricing.benchmark.stored_prices import StoredPrices
from models.cloud.enums import PriceUnit
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig
from models.pricing.benchmark.config.reference_source_config import ReferenceSourceConfig
from models.pricing.benchmark.prices.price_match import PriceMatch
from models.pricing.benchmark.prices.reference_price import ReferencePrice
from models.pricing.benchmark.prices.stored_item_price import StoredItemPrice
from models.pricing.benchmark.results.source_benchmark import SourceBenchmark
from models.pricing.enums import BenchmarkSource, BenchmarkStatus, MatchVerdict


class PriceMatcher:
    """Compare each outside price with the stored price of the same item and region.

    Attributes:
        HUNDRED (ClassVar[Decimal]): Percent.
        PLACES (ClassVar[Decimal]): The rounding of the differences.
        config (BenchmarkConfig): The tolerances and the outliers listed.
        stored (StoredPrices): The stored prices.
        logger (Logger): The matcher logger.

    Notes:
        - The stored price is brought to the unit of the outside one (an hourly price times the source's hours per
          month for a monthly one) and to its currency: through US dollars, at the rate the source used when it
          gives one (the EU index converts at the ECB rate of its day), else at the latest stored rate.
        - A Google machine priced by a source is rebuilt from its family's stored core and memory prices when the
          source gives its virtual CPUs and memory.
        - The difference is in percent of the outside price, positive when the stored one is higher.
    """

    HUNDRED: ClassVar[Decimal] = Decimal(100)
    PLACES: ClassVar[Decimal] = Decimal("0.01")

    def __init__(self, config: BenchmarkConfig, stored: StoredPrices, logger: Optional[Logger] = None) -> None:
        """Initialize the matcher.

        Args:
            config (BenchmarkConfig): The tolerances and the outliers listed.
            stored (StoredPrices): The stored prices.
            logger (Optional[Logger]): The matcher logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.config = config
        self.stored = stored
        self.logger.debug(
            "Price matcher ready: same within %s %%, close within %s %%.", config.same_pct, config.close_pct
        )

    ############################
    # Internal Helpers Methods #
    ############################

    def _ours(self, reference: ReferencePrice, stored: StoredItemPrice, hours: Decimal) -> Optional[Decimal]:
        """Bring a stored price to the unit and currency of an outside one.

        Args:
            reference (ReferencePrice): The outside price.
            stored (StoredItemPrice): The stored hourly price.
            hours (Decimal): The hours of a month of the source.

        Returns:
            Optional[Decimal]: The stored price as the outside one, `None` when a currency has no rate.
        """
        price = stored.price * hours if reference.unit is PriceUnit.MONTH else stored.price
        if reference.unit is PriceUnit.MONTH:
            self.logger.debug("%s per hour times %s hours: %s per month.", stored.price, hours, price)
        if stored.currency == reference.currency:
            return price
        source_rate = self.stored.rates.get(stored.currency)
        if reference.currency == "USD":
            target_rate: Optional[Decimal] = Decimal(1)
        else:
            target_rate = reference.usd_per_unit or self.stored.rates.get(reference.currency)
        if source_rate is None or target_rate is None:
            self.logger.debug(
                "No rate from %s to %s: %s not compared.", stored.currency, reference.currency, stored.sku_key
            )
            return None
        converted = price * source_rate / target_rate
        self.logger.debug(
            "%s %s converted to %s %s (%s USD per %s, %s USD per %s%s).",
            price,
            stored.currency,
            converted,
            reference.currency,
            source_rate,
            stored.currency,
            target_rate,
            reference.currency,
            ", the source's rate" if reference.usd_per_unit else "",
        )
        return converted

    def _distance(self, match: PriceMatch) -> Decimal:
        """Measure how far a stored price is from the outside one.

        Args:
            match (PriceMatch): The two prices.

        Returns:
            Decimal: The absolute difference, in percent (0 when not compared).
        """
        return abs(match.difference_pct) if match.difference_pct is not None else Decimal(0)

    def _verdict(self, difference: Decimal) -> MatchVerdict:
        """Judge a difference.

        Args:
            difference (Decimal): The difference, in percent.

        Returns:
            MatchVerdict: Same, close or far.
        """
        distance = abs(difference)
        if distance <= self.config.same_pct:
            return MatchVerdict.SAME
        return MatchVerdict.CLOSE if distance <= self.config.close_pct else MatchVerdict.FAR

    ############################
    # Publicly Exposed Methods #
    ############################

    def match(self, reference: ReferencePrice, source: ReferenceSourceConfig) -> PriceMatch:
        """Compare an outside price with the stored one of its item and region.

        Args:
            reference (ReferencePrice): The outside price.
            source (ReferenceSourceConfig): Its source (the hours of its months).

        Returns:
            PriceMatch: The two prices and the verdict.
        """
        stored = self.stored.find(reference.provider, reference.item, reference.region)
        if stored is None and reference.vcpu is not None and reference.memory_gib is not None:
            stored = self.stored.rebuild(
                reference.provider, reference.item, reference.region, reference.vcpu, reference.memory_gib
            )
        ours = self._ours(reference, stored, source.hours_per_month) if stored is not None else None
        if stored is None or ours is None or ours <= 0:
            self.logger.debug(
                "%s %s in %s: no stored price to compare (%s).",
                reference.source.value,
                reference.item,
                reference.region,
                "no rate" if stored is not None else "not stored",
            )
            return PriceMatch(reference=reference, verdict=MatchVerdict.MISSING)
        difference = ((ours - reference.price) / reference.price * self.HUNDRED).quantize(self.PLACES)
        verdict = self._verdict(difference)
        self.logger.debug(
            "%s %s in %s: outside %s %s, stored %s (%s), %s%% %s.",
            reference.source.value,
            reference.item,
            reference.region,
            reference.price,
            reference.currency,
            ours.quantize(Decimal("0.000001")),
            stored.sku_key,
            difference,
            verdict.value,
        )
        return PriceMatch(
            reference=reference,
            stored=stored,
            ours=ours.quantize(Decimal("0.000001")),
            difference_pct=difference,
            verdict=verdict,
        )

    def summarise(
        self, source: BenchmarkSource, config: ReferenceSourceConfig, matches: List[PriceMatch], notes: List[str]
    ) -> SourceBenchmark:
        """Sum up the comparison with a source.

        Args:
            source (BenchmarkSource): The source.
            config (ReferenceSourceConfig): Its configuration.
            matches (List[PriceMatch]): Its prices and the stored ones.
            notes (List[str]): What the report says about it, besides its configured notes.

        Returns:
            SourceBenchmark: The counts, the median distance and the farthest prices.
        """
        compared = [match for match in matches if match.difference_pct is not None]
        distances = [abs(match.difference_pct) for match in compared if match.difference_pct is not None]
        farthest = sorted(compared, key=self._distance, reverse=True)
        far = sum(1 for match in compared if match.verdict is MatchVerdict.FAR)
        if far:
            self.logger.warning(
                "%d prices of %s are far from the stored ones, the farthest %s in %s at %s%%.",
                far,
                source.value,
                farthest[0].reference.item,
                farthest[0].reference.region,
                farthest[0].difference_pct,
            )
        verdicts = [match.verdict for match in compared]
        if not compared:
            self.logger.warning("No price of %s matches a stored one.", source.value)
        missing = len(matches) - len(compared)
        if matches and missing / len(matches) > Decimal("0.5"):
            self.logger.warning(
                "%d of the %d prices of %s have no stored price: check the item names and regions.",
                missing,
                len(matches),
                source.value,
            )
        rebuilt = sum(1 for match in compared if match.stored is not None and match.stored.rebuilt)
        if rebuilt:
            self.logger.info(
                "%d prices of %s were compared with machines rebuilt from components.", rebuilt, source.value
            )
        return SourceBenchmark(
            source=source,
            title=config.title,
            kind=config.kind,
            status=BenchmarkStatus.OK,
            references=len(matches),
            matched=len(compared),
            same=verdicts.count(MatchVerdict.SAME),
            close=verdicts.count(MatchVerdict.CLOSE),
            far=verdicts.count(MatchVerdict.FAR),
            median_abs_pct=Decimal(median(distances)).quantize(self.PLACES) if distances else None,
            outliers=[match for match in farthest[: self.config.outliers] if match.verdict is not MatchVerdict.SAME],
            licence=config.licence,
            credit=config.credit,
            notes=[*config.notes, *notes],
        )
