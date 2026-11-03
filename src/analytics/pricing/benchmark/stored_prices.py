from __future__ import annotations

# Standard Library Imports.
import json
import re
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Set, Tuple

# Third Party Imports.
from pydantic import ValidationError

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig
from models.pricing.benchmark.config.stored_filter import StoredFilter
from models.pricing.benchmark.prices.stored_item_price import StoredItemPrice
from storage.repositories.pricing.internals.benchmark.instance_parameters import InstanceParameters
from storage.repositories.pricing.price_benchmark_queries import InstancePrice, PriceBenchmarkQueries


class StoredPrices:
    """The stored current on-demand prices of the items the outside sources price, by provider, item and region.

    Attributes:
        PREFIX (ClassVar[str]): The prefix of the Azure machine names left out of the comparison name.
        DROPPED (ClassVar[re.Pattern[str]]): The characters left out of a comparison name.
        COMPONENT (ClassVar[re.Pattern[str]]): A machine component's comparison name (`n2-core`, `e2-ram`).
        queries (PriceBenchmarkQueries): Reads the stored prices.
        config (BenchmarkConfig): Which stored prices are each provider's instance prices.
        index (Dict[Tuple[CloudProvider, str, str], StoredItemPrice]): The price of each item and region (the
            lowest when several), machine components included.
        names (Dict[Tuple[CloudProvider, str], str]): The stored name of each item (`Standard_D2s_v3`).
        loaded (Set[CloudProvider]): The providers read.
        excluded (Dict[CloudProvider, int]): The prices left out by the label pattern (spot meters).
        ambiguous (Dict[CloudProvider, int]): The items and regions with several different prices.
        rates (Dict[str, Decimal]): The latest US dollars per unit of each currency.
        logger (Logger): The prices logger.

    Notes:
        - The comparison name of an item is its name lower-cased, without the `Standard_` prefix, underscores and
          spaces: Azure's `Standard_D2s_v3`, Vantage's `d2sv3` and the index's `Standard_D2s_v3` meet as `d2sv3`.
        - Google prices its machines by component: `rebuild` prices a machine as its virtual CPUs times its
          family's core price plus its memory times the family's memory price, in the region.
    """

    PREFIX: ClassVar[str] = "standard_"
    DROPPED: ClassVar[re.Pattern[str]] = re.compile(r"[\s_]+")
    COMPONENT: ClassVar[re.Pattern[str]] = re.compile(r"^([a-z0-9]+)-(core|ram)$")

    def __init__(
        self, queries: PriceBenchmarkQueries, config: BenchmarkConfig, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the prices.

        Args:
            queries (PriceBenchmarkQueries): Reads the stored prices.
            config (BenchmarkConfig): Which stored prices are each provider's instance prices.
            logger (Optional[Logger]): The prices logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.queries = queries
        self.config = config
        self.index: Dict[Tuple[CloudProvider, str, str], StoredItemPrice] = {}
        self.names: Dict[Tuple[CloudProvider, str], str] = {}
        self.loaded: Set[CloudProvider] = set()
        self.excluded: Dict[CloudProvider, int] = {}
        self.ambiguous: Dict[CloudProvider, int] = {}
        self.rates: Dict[str, Decimal] = {}
        self.logger.debug("Stored price index ready for %d provider filters.", len(config.stored))

    ############################
    # Internal Helpers Methods #
    ############################

    def _add(self, price: StoredItemPrice, name: str) -> None:
        """Index a stored price, keeping the lowest of an item and region.

        Args:
            price (StoredItemPrice): The price.
            name (str): The item's stored name.
        """
        slot = (price.provider, price.item, price.region)
        held = self.index.get(slot)
        if held is not None and held.price != price.price:
            self.ambiguous[price.provider] = self.ambiguous.get(price.provider, 0) + 1
            self.logger.debug(
                "Several %s prices of %s in %s: %s (%s) and %s (%s), the lowest kept.",
                price.provider.value,
                price.item,
                price.region,
                held.price,
                held.sku_key,
                price.price,
                price.sku_key,
            )
        if held is None or price.price < held.price:
            self.index[slot] = price
        self.names.setdefault((price.provider, price.item), name)

    def _price(
        self, provider: CloudProvider, item: str, region: str, row: Tuple[Decimal, str, str, str]
    ) -> Optional[StoredItemPrice]:
        """Build a stored price from its row.

        Args:
            provider (CloudProvider): The provider.
            item (str): The comparison name.
            region (str): The region.
            row (Tuple[Decimal, str, str, str]): The price, currency, key and source kind.

        Returns:
            Optional[StoredItemPrice]: The price, `None` when a field is malformed (logged).
        """
        try:
            return StoredItemPrice(
                provider=provider,
                item=item,
                region=region,
                price=row[0],
                currency=row[1],
                sku_key=row[2][:1000],
                source_kind=row[3],
            )
        except ValidationError as e:
            self.logger.debug("The stored price %s is left out: %s", row[2], e.errors()[0]["msg"])
            return None

    async def _components(self, provider: CloudProvider) -> None:
        """Index the stored core and memory prices of a provider's machine families.

        Args:
            provider (CloudProvider): The provider.

        Raises:
            StorageError: If they cannot be read.
        """
        rows = await self.queries.components(provider.value)
        added = 0
        for family, part, region, price, currency, sku_key, source_kind in rows:
            item = f"{family}-{part}"
            stored = self._price(provider, item, region, (price, currency, sku_key, source_kind))
            if stored is not None:
                self._add(stored, item)
                added += 1
        if rows:
            families = sorted({row[0] for row in rows})
            self.logger.info(
                "%d %s machine component prices indexed, %d families: %s.",
                added,
                provider.value,
                len(families),
                ", ".join(families),
            )
        else:
            self.logger.debug("No machine component price stored for %s.", provider.value)

    ############################
    # Publicly Exposed Methods #
    ############################

    def key(self, name: str) -> str:
        """Get the comparison name of an item.

        Args:
            name (str): The item as named by a source or stored.

        Returns:
            str: Its comparison name.
        """
        lowered = name.strip().lower()
        return self.DROPPED.sub("", lowered.removeprefix(self.PREFIX))

    def parameters(self, provider: CloudProvider) -> InstanceParameters:
        """Build the query parameters of a provider's comparable prices from its stored-price filter.

        Args:
            provider (CloudProvider): The provider.

        Returns:
            InstanceParameters: Its systems, required and absent attributes, and label attributes.
        """
        rules = self.config.stored.get(provider, StoredFilter())
        if provider not in self.config.stored:
            self.logger.warning("No stored-price filter for %s: every on-demand hourly price is read.", provider.value)
        self.logger.debug(
            "Stored %s prices read with: systems %s, attributes %s, absent %s, label %s, exclude %r.",
            provider.value,
            rules.os or "any",
            rules.attributes or "any",
            rules.absent or "none",
            rules.label_keys or "none",
            rules.exclude,
        )
        return InstanceParameters(
            provider=provider.value,
            os=list(rules.os),
            required=json.dumps(rules.attributes),
            absent=list(rules.absent),
            label_keys=list(rules.label_keys),
        )

    def excluded_label(self, provider: CloudProvider, label: str) -> bool:
        """Tell whether a stored price is left out by its label (Azure spot and low-priority meters).

        Args:
            provider (CloudProvider): The provider.
            label (str): The price's label.

        Returns:
            bool: Whether its provider's `exclude` pattern matches the label.
        """
        rules = self.config.stored.get(provider)
        return bool(rules and rules.exclude and re.search(rules.exclude, label))

    def fill(self, provider: CloudProvider, rows: Sequence[InstancePrice]) -> int:
        """Index stored instance prices of a provider (current ones, or those valid on a day).

        Args:
            provider (CloudProvider): The provider.
            rows (Sequence[InstancePrice]): Each price's instance type, region, price per hour, currency, key, source
                kind and label.

        Returns:
            int: The prices indexed (those left out by their label counted in `excluded`).
        """
        indexed = 0
        for name, region, price, currency, sku_key, source_kind, label in rows:
            if self.excluded_label(provider, label):
                self.excluded[provider] = self.excluded.get(provider, 0) + 1
                continue
            stored = self._price(provider, self.key(name), region, (price, currency, sku_key, source_kind))
            if stored is not None:
                self._add(stored, name)
                indexed += 1
        self.loaded.add(provider)
        self.logger.debug(
            "%d of %d %s prices indexed, %d left out by their label so far.",
            indexed,
            len(rows),
            provider.value,
            self.excluded.get(provider, 0),
        )
        return indexed

    async def load(self, provider: CloudProvider) -> None:
        """Read the stored current on-demand instance prices of a provider, once.

        Args:
            provider (CloudProvider): The provider.

        Raises:
            StorageError: If they cannot be read.
        """
        if provider in self.loaded:
            self.logger.debug("The stored %s prices are read already.", provider.value)
            return
        self.fill(provider, await self.queries.instances(self.parameters(provider)))
        await self._components(provider)
        if not self.rates:
            self.rates = await self.queries.fx()
            self.logger.debug(
                "Exchange rates read: %s.", ", ".join(f"{code} {rate}" for code, rate in sorted(self.rates.items()))
            )
        if not any(slot[0] is provider for slot in self.index):
            self.logger.warning(
                "No stored %s price is comparable: every outside price of theirs will be missing.", provider.value
            )
        self.logger.info(
            "Stored %s prices indexed: %d items and regions, %d spot or excluded rows, %d ambiguous.",
            provider.value,
            sum(1 for slot in self.index if slot[0] is provider),
            self.excluded.get(provider, 0),
            self.ambiguous.get(provider, 0),
        )

    def find(self, provider: CloudProvider, item: str, region: str) -> Optional[StoredItemPrice]:
        """Find the stored price of an item in a region.

        Args:
            provider (CloudProvider): The provider.
            item (str): The item, as a source names it.
            region (str): The stored region.

        Returns:
            Optional[StoredItemPrice]: The stored price, `None` when the item is not stored there.
        """
        found = self.index.get((provider, self.key(item), region))
        if found is None:
            self.logger.debug("No stored %s price of %s in %s.", provider.value, item, region)
        return found

    def rebuild(
        self, provider: CloudProvider, item: str, region: str, vcpu: Decimal, memory_gib: Decimal
    ) -> Optional[StoredItemPrice]:
        """Price a machine from its family's stored core and memory prices in a region.

        Args:
            provider (CloudProvider): The provider.
            item (str): The machine type (`e2-standard-2`), its family the part before the first dash.
            region (str): The stored region.
            vcpu (Decimal): Its virtual CPUs.
            memory_gib (Decimal): Its memory.

        Returns:
            Optional[StoredItemPrice]: The rebuilt hourly price, `None` when a component is not stored there.
        """
        family = self.key(item).split("-", 1)[0]
        core = self.index.get((provider, f"{family}-core", region))
        ram = self.index.get((provider, f"{family}-ram", region))
        if core is None or ram is None:
            self.logger.debug(
                "%s cannot be rebuilt in %s: no stored %s price.",
                item,
                region,
                " nor ".join(part for part, held in (("core", core), ("memory", ram)) if held is None),
            )
            return None
        if core.currency != ram.currency:
            self.logger.warning(
                "The %s components of %s are priced in %s and %s: not rebuilt.",
                family,
                region,
                core.currency,
                ram.currency,
            )
            return None
        self.logger.debug(
            "%s rebuilt in %s: %s vCPU x %s + %s GiB x %s %s.",
            item,
            region,
            vcpu,
            core.price,
            memory_gib,
            ram.price,
            core.currency,
        )
        return StoredItemPrice(
            provider=provider,
            item=self.key(item),
            region=region,
            price=vcpu * core.price + memory_gib * ram.price,
            currency=core.currency,
            sku_key=f"{core.sku_key} + {ram.sku_key}"[:1000],
            source_kind=core.source_kind,
            rebuilt=True,
        )

    def pairs(self, provider: CloudProvider, sample: int) -> List[Tuple[str, str]]:
        """Pick stored items and regions of a provider evenly, for the sources priced item by item.

        Args:
            provider (CloudProvider): The provider (read first with `load`).
            sample (int): The most pairs picked.

        Returns:
            List[Tuple[str, str]]: Each picked item's stored name and region, machine components left out.
        """
        slots = sorted(
            (self.names[(provider, item)], region)
            for owner, item, region in self.index
            if owner is provider and not self.COMPONENT.match(item)
        )
        if sample <= 0 or not slots:
            self.logger.debug("No %s item picked (sample %d).", provider.value, sample)
            return []
        step = max(1, len(slots) // sample)
        self.logger.debug("Picking one %s item in %d out of %d.", provider.value, step, len(slots))
        picked = slots[::step][:sample]
        self.logger.info("%d %s items and regions picked out of %d.", len(picked), provider.value, len(slots))
        return picked
