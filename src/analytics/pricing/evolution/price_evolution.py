from __future__ import annotations

# Standard Library Imports.
from datetime import UTC, date, datetime
from logging import Logger, getLogger
from typing import ClassVar, Dict, FrozenSet, List, Optional, Set, Tuple

# First Party Imports.
from analytics.pricing.comparison.comparison_loader import ComparisonLoader
from analytics.pricing.comparison.price_comparator import PriceComparator
from analytics.pricing.evolution.unit_converter import UnitConverter
from analytics.pricing.profiles.profile_cost_history import ProfileCostHistory
from models.cloud.enums import CloudProvider, PriceUnit
from models.correspondence.enums import MemberRole
from models.pricing.enums import LeftOutReason, PriceLineMode
from models.pricing.evolution.evolution_config import EvolutionConfig
from models.pricing.evolution.price_evolution_query import PriceEvolutionQuery
from models.pricing.evolution.results.left_out_service import LeftOutService
from models.pricing.evolution.results.price_evolution_line import PriceEvolutionLine
from models.pricing.evolution.results.price_evolution_result import PriceEvolutionResult
from models.pricing.evolution.results.priced_product import PricedProduct
from storage.repositories.pricing.internals.evolution.item_price_parameters import ItemPriceParameters
from storage.repositories.pricing.price_evolution_queries import ItemPrice, PriceEvolutionQueries, SampledPrice
from storage.storage import Storage

type MonthlyLine = Tuple[List[Tuple[date, float]], int, Optional[date], int]


class PriceEvolution:
    """Draw the evolution of the prices of providers and services, and of the equivalent services of other providers.

    Attributes:
        REGIONS_PER_ITEM (ClassVar[int]): The most regional prices followed per item of a line.
        UNCOMPARED (ClassVar[FrozenSet[PriceUnit]]): The units compared to nothing (a one-time fee, an unknown unit).
        storage (Storage): The open storage.
        config (EvolutionConfig): The scope of the chart.
        queries (PriceEvolutionQueries): The price evolution queries.
        comparator (PriceComparator): Reads the priced item of a price, to follow its history across sources.
        units (UnitConverter): Converts the prices of a unit into another of its family.
        logger (Logger): The analysis logger.

    Notes:
        - A line follows priced items: each current price sampled, followed back through its key and through its
          comparison key (`PriceComparator`), so that the archived pricing pages of the same item count.
        - Like-for-like mode (the default): the monthly change of the items priced in two consecutive months,
          chained back from the latest median, so that a change of sources or of the mix of items moves no line.
          Median mode: the monthly median of its items. Both in US dollars per unit compared (converted at each
          month end), a price in another unit of the same family converted (a monthly price per hour, 730 hours).
        - A line per service picked. Without a service picked, a line per provider picked: its services of the
          category. The unit is the one asked, else the most common of the most common family of units.
        - The equivalent services are the other members of the correspondences of the services picked, at the
          providers picked (every provider when none is), the partial ones when asked: each makes a line too.
        - Detail mode: the prices of the first service picked as stated (in their currency), those with the longest
          history first, each drawn as steps from one change to the next.
        - Profile mode (a usage profile picked): a line per provider, the monthly cost of the profile
          (`ProfileCostHistory`), the providers missing an item named in `left_out`.
        - At most `max_lines` lines are drawn: the services picked first, then their equivalents. The others, and
          the services without price in the unit, are named in `left_out` with the reason.
    """

    REGIONS_PER_ITEM: ClassVar[int] = 3
    UNCOMPARED: ClassVar[FrozenSet[PriceUnit]] = frozenset({PriceUnit.OTHER, PriceUnit.ONE_TIME})

    def __init__(
        self,
        storage: Storage,
        config: EvolutionConfig,
        comparator: Optional[PriceComparator] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the analysis.

        Args:
            storage (Storage): The open storage.
            config (EvolutionConfig): The scope of the chart.
            comparator (Optional[PriceComparator]): Reads the priced items, else built from the rules file.
            logger (Optional[Logger]): The analysis logger.

        Raises:
            PricingFileError: If the comparison rules cannot be read.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.storage = storage
        self.config = config
        self.queries = PriceEvolutionQueries(storage.database, config.timeout_s)
        self.comparator = comparator if comparator else PriceComparator(ComparisonLoader().load())
        self.units = UnitConverter(config.durations)

    ############################
    # Internal Helpers Methods #
    ############################

    def _since(self, query: PriceEvolutionQuery) -> date:
        """Get the first month drawn.

        Args:
            query (PriceEvolutionQuery): What is drawn.

        Returns:
            date: The month asked, else the configured one.
        """
        return query.since if query.since is not None else self.config.since

    async def _picked(self, query: PriceEvolutionQuery) -> List[PricedProduct]:
        """Read the services picked, or those of the providers picked in the category.

        Args:
            query (PriceEvolutionQuery): What is drawn.

        Returns:
            List[PricedProduct]: The services, in the order picked (by provider and name for a category).

        Raises:
            StorageReadError: If they cannot be read.
        """
        if query.product_ids:
            self.logger.debug("Reading the %d services picked.", len(query.product_ids))
            rows = await self.queries.named(query.product_ids)
        else:
            category = query.category or self.config.default_category
            self.logger.debug("Reading the services of %d providers in category %r.", len(query.providers), category)
            rows = await self.queries.products(
                [provider.value for provider in query.providers], category, self.config.max_products
            )
        if not rows:
            self.logger.warning("No priced service found for the services or the category picked.")
        self.logger.debug("%d services picked.", len(rows))
        return [PricedProduct(id=row[0], provider=CloudProvider(row[1]), name=row[2]) for row in rows]

    async def _equivalents(self, query: PriceEvolutionQuery) -> List[PricedProduct]:
        """Read the equivalent services of the services picked, when asked.

        Args:
            query (PriceEvolutionQuery): What is drawn.

        Returns:
            List[PricedProduct]: The equivalents, by provider and name, none when not asked.

        Raises:
            StorageReadError: If they cannot be read.
        """
        if not query.equivalents or not query.product_ids:
            self.logger.debug("No equivalent service asked.")
            return []
        rows = await self.queries.equivalents(
            query.product_ids, [provider.value for provider in query.providers], query.partial
        )
        equivalents = [
            PricedProduct(
                id=row[0],
                provider=CloudProvider(row[1]),
                name=row[2],
                concept=row[3],
                role=MemberRole(row[4]),
                confidence=row[5],
                of=row[6],
            )
            for row in rows
        ]
        self.logger.info("%d equivalent services of %d services found.", len(equivalents), len(query.product_ids))
        return equivalents

    def _chosen(self, units: List[Tuple[str, int]]) -> Optional[str]:
        """Choose the unit compared among the units of some prices.

        Args:
            units (List[Tuple[str, int]]): Each unit and its prices, the most common first.

        Returns:
            Optional[str]: The most common unit of the most common family of units (the prices per month and per
                minute count for the hourly ones), `None` without unit.
        """
        if not units:
            self.logger.warning("No price to compare.")
            return None
        families: Dict[str, int] = {}
        for unit, count in units:
            family = self.units.family(unit)
            name = unit if family is None else f"family:{family}"
            families[name] = families.get(name, 0) + count
        best = max(families, key=lambda name: families[name])
        chosen = next(unit for unit, _ in units if unit == best or f"family:{self.units.family(unit)}" == best)
        self.logger.debug("Units of the prices: %s, %s compared.", ", ".join(f"{u} ({c})" for u, c in units), chosen)
        return chosen

    async def _unit(self, ids: List[int], query: PriceEvolutionQuery) -> Optional[str]:
        """Choose the unit compared for some services.

        Args:
            ids (List[int]): The services drawn.
            query (PriceEvolutionQuery): What is drawn.

        Returns:
            Optional[str]: The unit asked, else the most common one of the most common family of units, `None`
                without price.

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        if query.unit is not None:
            self.logger.debug("Unit %s asked for %d services.", query.unit.value, len(ids))
            return query.unit.value
        return self._chosen(await self.queries.units(ids, query.on_demand, self.config.items_per_link))

    def _item_key(self, price: SampledPrice) -> str:
        """Get the comparison key of a sampled current price: stored for a page price, else read from its fields.

        Args:
            price (SampledPrice): The price.

        Returns:
            str: Its key, empty when its texts name no item.
        """
        _, provider, _, unit, kind, model, term, instance_type, os, attributes, stored, _ = price
        if stored is not None:
            return stored
        if provider not in CloudProvider:
            self.logger.warning("Price of the unknown provider %r: no comparison key.", provider)
            return ""
        key = self.comparator.key(CloudProvider(provider), kind, unit, model, term, instance_type, os, attributes)
        return key or ""

    def _parameters(
        self,
        sampled: List[SampledPrice],
        bridges: Set[Tuple[int, str]],
        by_provider: bool,
        unit: str,
        query: PriceEvolutionQuery,
    ) -> ItemPriceParameters:
        """Build the parameters of the monthly prices of the items sampled.

        Args:
            sampled (List[SampledPrice]): The sampled current prices.
            bridges (Set[Tuple[int, str]]): The service and key of the sampled prices whose item has archived page
                prices, followed first.
            by_provider (bool): Whether the items of a provider make one line (else one per service).
            unit (str): The unit compared.
            query (PriceEvolutionQuery): What is drawn.

        Returns:
            ItemPriceParameters: The items, once per line and key, the units read and their factors, the regions
                the pages show, the regions read, the pricing model and the first month.

        Notes:
            A line follows at most `max_items` items, and an item at most `REGIONS_PER_ITEM` of its regional prices,
            those of the region its provider's pages show first. Only the prices of that region (or of a provider
            pricing the same everywhere) follow their comparison key to the archived page prices: a page showed one
            region, compared to the same region.
        """
        shown = {
            provider.value: region
            for provider in dict.fromkeys(CloudProvider(price[1]) for price in sampled if price[1] in CloudProvider)
            if (region := self.comparator.page_region(provider)) is not None
        }
        ordered = sorted(
            sampled, key=lambda price: ((price[0], price[2]) not in bridges, price[11] != shown.get(price[1]), price[2])
        )
        items: Dict[str, Dict[str, int]] = {}
        seen: Set[Tuple[str, str, str]] = set()
        groups: List[str] = []
        providers: List[str] = []
        keys: List[str] = []
        compared: List[str] = []
        for price in ordered:
            group = price[1] if by_provider else str(price[0])
            if (group, price[1], price[2]) in seen:
                continue
            region = shown.get(price[1])
            key = self._item_key(price) if region is None or price[11] in (region, "global") else ""
            followed = items.setdefault(group, {})
            item = key or price[2]
            if item not in followed and len(followed) >= self.config.max_items:
                continue
            if followed.get(item, 0) >= self.REGIONS_PER_ITEM:
                continue
            followed[item] = followed.get(item, 0) + 1
            seen.add((group, price[1], price[2]))
            groups.append(group)
            providers.append(price[1])
            keys.append(price[2])
            compared.append(key)
        conversions = self.units.conversions(unit)
        if any(len(followed) >= self.config.max_items for followed in items.values()):
            self.logger.warning("Lines capped at %d items each.", self.config.max_items)
        self.logger.debug("%d prices followed, %d with a comparison key.", len(keys), sum(1 for key in compared if key))
        return ItemPriceParameters(
            groups=groups,
            providers=providers,
            sku_keys=keys,
            compare_keys=compared,
            units=[name for name, _ in conversions],
            factors=[factor for _, factor in conversions],
            page_providers=list(shown),
            page_regions=list(shown.values()),
            regions=list(query.regions),
            on_demand=query.on_demand,
            since=self._since(query),
        )

    def _chain(self, rows: List[ItemPrice], like_for_like: bool) -> Dict[str, MonthlyLine]:
        """Make the points of each line from the monthly prices of its items.

        Args:
            rows (List[ItemPrice]): Each line's monthly median, items, median change and chained items, oldest first.
            like_for_like (bool): Whether a line follows the changes of the same items, anchored on its latest median
                (else it is the monthly median of its items).

        Returns:
            Dict[str, MonthlyLine]: Each line's points, items behind its latest point, last archived month and chain
                breaks (months without item priced the month before).
        """
        grouped: Dict[str, List[ItemPrice]] = {}
        for row in rows:
            grouped.setdefault(row[0], []).append(row)
        lines: Dict[str, MonthlyLine] = {}
        for group, months in grouped.items():
            values = [float(month[2]) for month in months]
            breaks = 0
            if like_for_like:
                for index in range(len(months) - 2, -1, -1):
                    ratio, chained = months[index + 1][4], months[index + 1][5]
                    if ratio is not None and chained and ratio > 0:
                        values[index] = values[index + 1] / float(ratio)
                    else:
                        breaks += 1
            archived = [month[1] for month in months if month[6]]
            lines[group] = (
                [(month[1], value) for month, value in zip(months, values, strict=True)],
                months[-1][3],
                max(archived) if archived else None,
                breaks,
            )
        self.logger.debug("%d lines made, %d chain breaks.", len(lines), sum(line[3] for line in lines.values()))
        return lines

    def _note(self, line: MonthlyLine, like_for_like: bool) -> str:
        """Say how a line's history is followed, for its hover.

        Args:
            line (MonthlyLine): The line's points, items, last archived month and chain breaks.
            like_for_like (bool): Whether it follows the changes of the same items.

        Returns:
            str: Its items, its sources and how it is drawn.
        """
        points, items, archived, breaks = line
        parts = [f"{items} priced items"]
        if archived is not None:
            parts.append(f"archived prices until {archived:%Y-%m}, live after")
        if like_for_like:
            parts.append("same items month to month" + (f", {breaks} restarts" if breaks else ""))
        return " · ".join(parts) if points else ""

    def _source(self, provider: CloudProvider, lines: List[MonthlyLine]) -> str:
        """Say where the history of a provider's lines comes from.

        Args:
            provider (CloudProvider): The provider.
            lines (List[MonthlyLine]): Its lines.

        Returns:
            str: Its first month, and its archive span.
        """
        first = min((line[0][0][0] for line in lines if line[0]), default=None)
        archived = max((line[2] for line in lines if line[2] is not None), default=None)
        if first is None:
            self.logger.debug("The lines of %s hold no point: no source named.", provider.value)
            return ""
        if archived is None:
            return f"{provider.value}: live prices since {first:%Y-%m}"
        return f"{provider.value}: archived prices {first:%Y-%m} to {archived:%Y-%m}, live after"

    async def _monthly(self, query: PriceEvolutionQuery) -> PriceEvolutionResult:
        """Draw the monthly prices of the services or providers picked, and of their equivalents.

        Args:
            query (PriceEvolutionQuery): What is drawn.

        Returns:
            PriceEvolutionResult: The lines, the services not drawn and where the history comes from.

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        picked = await self._picked(query)
        equivalents = await self._equivalents(query)
        products = picked + [product for product in equivalents if product.id not in {item.id for item in picked}]
        if not products:
            self.logger.error("Nothing to draw: no priced service picked.")
            return PriceEvolutionResult(mode=query.mode, message="No priced service among those picked.")
        ids = [product.id for product in products]
        by_provider = not query.product_ids
        like_for_like = query.mode is PriceLineMode.LIKE_FOR_LIKE
        drawn_ids = ids if by_provider else ids[: self.config.max_lines * 2]
        read = (
            [name for name, _ in self.units.conversions(query.unit.value)]
            if query.unit is not None
            else [unit.value for unit in PriceUnit if unit not in self.UNCOMPARED]
        )
        sampled = await self.queries.sample(drawn_ids, read, query.regions, query.on_demand, self.config.items_per_link)
        unkeyed = set(self.comparator.catalog.unkeyed_apis)
        keyed = [product for product in products if product.id in drawn_ids and product.provider not in unkeyed]
        bridged = await self.queries.bridges(
            [product.id for product in keyed],
            sorted({product.provider.value for product in keyed}),
            read,
            query.regions,
            query.on_demand,
            self.config.items_per_link,
            {
                provider.value: region
                for provider in dict.fromkeys(product.provider for product in keyed)
                if (region := self.comparator.page_region(provider)) is not None
            },
        )
        bridges = {(price[0], price[2]) for price in bridged}
        sampled = bridged + sampled
        counts: Dict[str, int] = {}
        for price in sampled:
            counts[price[3]] = counts.get(price[3], 0) + 1
        unit = (
            query.unit.value
            if query.unit is not None
            else self._chosen(sorted(counts.items(), key=lambda pair: (-pair[1], pair[0])))
        )
        if unit is None:
            self.logger.error("The services picked have no price.")
            return PriceEvolutionResult(mode=query.mode, message="The services picked have no price.")
        units = {name for name, _ in self.units.conversions(unit)}
        sampled = [price for price in sampled if price[3] in units]
        rows = await self.queries.items(self._parameters(sampled, bridges, by_provider, unit, query))
        series = self._chain(rows, like_for_like)
        lines: List[PriceEvolutionLine] = []
        left_out: List[LeftOutService] = []
        if by_provider:
            for provider in dict.fromkeys(product.provider for product in products):
                line = series.get(provider.value)
                if line is None or not line[0]:
                    left_out.append(
                        LeftOutService(
                            provider=provider,
                            name=query.category or self.config.default_category,
                            reason=LeftOutReason.OTHER_UNIT,
                        )
                    )
                    continue
                lines.append(
                    PriceEvolutionLine(
                        key=f"provider:{provider.value}",
                        label=query.category or self.config.default_category,
                        provider=provider,
                        points=line[0],
                        count=line[1],
                        note=self._note(line, like_for_like),
                        archived_until=line[2],
                    )
                )
        else:
            for product in products:
                if product.id not in drawn_ids:
                    left_out.append(
                        LeftOutService(provider=product.provider, name=product.name, reason=LeftOutReason.OVER_LINES)
                    )
                    continue
                line = series.get(str(product.id))
                if line is None or not line[0]:
                    left_out.append(
                        LeftOutService(provider=product.provider, name=product.name, reason=LeftOutReason.OTHER_UNIT)
                    )
                    continue
                note = self._note(line, like_for_like)
                lines.append(
                    PriceEvolutionLine(
                        key=f"product:{product.id}",
                        label=product.name[:300],
                        provider=product.provider,
                        product_id=product.id,
                        equivalent=product.concept is not None,
                        points=line[0],
                        count=line[1],
                        note=(note if product.concept is None else f"{product.concept} · {note}")[:400],
                        archived_until=line[2],
                    )
                )
        left_out.extend(
            LeftOutService(provider=line.provider, name=line.label, reason=LeftOutReason.OVER_LINES)
            for line in lines[self.config.max_lines :]
        )
        lines = lines[: self.config.max_lines]
        drawn = {line.key: series.get(line.key.split(":", 1)[1]) for line in lines}
        sources = [
            source
            for provider in dict.fromkeys(line.provider for line in lines)
            if (
                source := self._source(
                    provider,
                    [found for line in lines if line.provider is provider and (found := drawn[line.key]) is not None],
                )
            )
        ]
        single = bool(lines) and all(len(line.points) < 2 for line in lines)
        message = (
            "These prices have a single month of history so far: the lines grow with each crawl and with the "
            "archived history backfilled."
            if single
            else ("" if lines else f"No price in {unit} (or a unit converted to it) for the services picked.")
        )
        self.logger.info("Price evolution drawn: %d lines in %s, %d left out.", len(lines), unit, len(left_out))
        return PriceEvolutionResult(
            mode=query.mode,
            unit=f"USD per {unit}",
            lines=lines,
            left_out=left_out,
            sources=sources,
            message=message,
        )

    def _steps(self, points: List[Tuple[datetime, float]]) -> List[Tuple[date, float]]:
        """Draw the prices of a dimension as steps.

        Args:
            points (List[Tuple[datetime, float]]): Each start and price, oldest first.

        Returns:
            List[Tuple[date, float]]: Each price at its start and before the next one (today for the last).
        """
        steps: List[Tuple[date, float]] = []
        for index, (start, price) in enumerate(points):
            stop = points[index + 1][0] if index + 1 < len(points) else datetime.now(UTC)
            steps.append((start.date(), price))
            steps.append((max(stop.date(), start.date()), price))
        return steps

    async def _detail(self, query: PriceEvolutionQuery) -> PriceEvolutionResult:
        """Draw the prices of the first service picked, those with the longest history first.

        Args:
            query (PriceEvolutionQuery): What is drawn.

        Returns:
            PriceEvolutionResult: A line per priced dimension, in its currency.

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        if not query.product_ids:
            self.logger.warning("The detail needs a service picked.")
            return PriceEvolutionResult(mode=query.mode, message="Pick a service to see its prices one by one.")
        service = query.product_ids[0]
        unit = await self._unit([service], query)
        if unit is None:
            return PriceEvolutionResult(mode=query.mode, message="The service picked has no price.")
        dimensions = await self.queries.dimensions(
            [service], [unit], query.on_demand, self.config.sample_per_link, self.config.max_lines
        )
        if not dimensions:
            return PriceEvolutionResult(mode=query.mode, message=f"The service picked has no price in {unit}.")
        currency = dimensions[0][4]
        kept = [dimension for dimension in dimensions if dimension[4] == currency]
        points: Dict[Tuple[str, str], List[Tuple[datetime, float]]] = {}
        for provider in dict.fromkeys(dimension[0] for dimension in kept):
            keys = [dimension[1] for dimension in kept if dimension[0] == provider]
            for sku_key, when, price in await self.storage.price_analysis.history_points(provider, keys):
                points.setdefault((provider, sku_key), []).append((when, float(price)))
        lines = [
            PriceEvolutionLine(
                key=f"{provider}/{sku_key}"[:900],
                label=label or sku_key[:300],
                provider=CloudProvider(provider),
                product_id=service,
                points=self._steps(points.get((provider, sku_key), [])),
                count=rows,
            )
            for provider, sku_key, label, _, _, rows in kept
            if points.get((provider, sku_key))
        ]
        left_out = [
            LeftOutService(
                provider=CloudProvider(provider),
                name=label or sku_key[:300],
                reason=LeftOutReason.OTHER_CURRENCY,
                detail=other,
            )
            for provider, sku_key, label, _, other, _ in dimensions
            if other != currency
        ]
        single = all(rows < 2 for *_, rows in kept)
        message = "These prices never changed in the stored history so far." if single else ""
        self.logger.info("Price detail of the service %d drawn: %d prices in %s.", service, len(lines), currency)
        return PriceEvolutionResult(
            mode=query.mode, unit=f"{currency} per {unit}", lines=lines, left_out=left_out, message=message
        )

    async def _profile(self, query: PriceEvolutionQuery, name: str) -> PriceEvolutionResult:
        """Draw the monthly cost of a usage profile at the providers picked.

        Args:
            query (PriceEvolutionQuery): What is drawn.
            name (str): The profile.

        Returns:
            PriceEvolutionResult: A line per provider, in US dollars per month.

        Raises:
            StorageReadError: If the profile or the prices cannot be read.
        """
        profile = await self.storage.usage_profiles.read(name)
        if profile is None:
            self.logger.error("The usage profile %r is not stored.", name)
            return PriceEvolutionResult(mode=query.mode, message=f"The usage profile {name!r} is not stored.")
        costs = await ProfileCostHistory(self.storage, self.config, self.logger).run(
            profile, query.providers, query.regions, query.since
        )
        lines = [
            PriceEvolutionLine(
                key=f"profile:{cost.provider.value}",
                label=profile.name[:300],
                provider=cost.provider,
                points=cost.points,
                count=len(cost.breakdown),
                note=" · ".join(f"{label} {value:,.2f} USD" for label, value in cost.breakdown)[:400],
            )
            for cost in costs
            if cost.points
        ]
        left_out = [
            LeftOutService(
                provider=cost.provider,
                name=profile.name[:300],
                reason=LeftOutReason.MISSING_ITEM,
                detail=", ".join(cost.missing)[:200],
            )
            for cost in costs
            if cost.missing
        ]
        sources = [f"{line.provider.value}: priced since {line.points[0][0]:%Y-%m}" for line in lines if line.points]
        single = bool(lines) and all(len(line.points) < 2 for line in lines)
        message = (
            "Every item of the profile is priced together for one month so far: the lines grow as the price history of "
            "each item is filled."
            if single
            else ("" if lines else "No provider prices every item of the profile.")
        )
        self.logger.info("Profile %r drawn at %d providers, %d left out.", name, len(lines), len(left_out))
        return PriceEvolutionResult(
            mode=query.mode,
            unit="USD per month",
            lines=lines,
            left_out=left_out,
            sources=sources,
            message=message,
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    async def categories(self, providers: List[CloudProvider]) -> List[Tuple[str, str, int]]:
        """List the taxonomy categories with priced services, for the category picker.

        Args:
            providers (List[CloudProvider]): The providers, every provider when empty.

        Returns:
            List[Tuple[str, str, int]]: Each category's slug, name and priced services, by name.

        Raises:
            StorageReadError: If they cannot be read.
        """
        self.logger.debug("Listing the priced categories of %d providers.", len(providers))
        categories = await self.queries.categories([provider.value for provider in providers])
        self.logger.debug("%d priced categories listed.", len(categories))
        return categories

    async def products(self, providers: List[CloudProvider], category: str) -> List[PricedProduct]:
        """List the priced services of some providers in a category, for the service picker.

        Args:
            providers (List[CloudProvider]): The providers, every provider when empty.
            category (str): The taxonomy category, every category when empty.

        Returns:
            List[PricedProduct]: The services, by provider and name.

        Raises:
            StorageReadError: If they cannot be read.
        """
        rows = await self.queries.products(
            [provider.value for provider in providers], category, self.config.max_products
        )
        self.logger.debug("%d priced services of %d providers in category %r.", len(rows), len(providers), category)
        return [PricedProduct(id=row[0], provider=CloudProvider(row[1]), name=row[2]) for row in rows]

    async def regions(self, ids: List[int], on_demand: bool) -> List[str]:
        """List the regions of some services, for the region picker.

        Args:
            ids (List[int]): The services.
            on_demand (bool): Whether only the on-demand prices count.

        Returns:
            List[str]: The regions, the most priced first (of a sample of the prices).

        Raises:
            StorageReadError: If they cannot be read.
        """
        if not ids:
            self.logger.debug("No service picked: no region offered.")
            return []
        regions = [region for region, _ in await self.queries.regions(ids, on_demand, self.config.sample_per_link)]
        self.logger.debug("%d regions offered for %d services.", len(regions), len(ids))
        return regions

    async def run(self, query: PriceEvolutionQuery) -> PriceEvolutionResult:
        """Draw what is asked.

        Args:
            query (PriceEvolutionQuery): The providers and services picked, the unit, the mode and the equivalents.

        Returns:
            PriceEvolutionResult: The lines, their unit, the services left out and what to say.

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        self.logger.info(
            "Drawing the price evolution: %d providers, %d services, %s mode%s.",
            len(query.providers),
            len(query.product_ids),
            query.mode.value,
            " with the equivalents" if query.equivalents else "",
        )
        if query.profile is not None:
            return await self._profile(query, query.profile)
        match query.mode:
            case PriceLineMode.DETAIL:
                return await self._detail(query)
            case _:
                return await self._monthly(query)
