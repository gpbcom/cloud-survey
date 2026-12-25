from __future__ import annotations

# Standard Library Imports.
import re
from decimal import ROUND_HALF_UP, Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, Iterator, List, Optional, Tuple

# Third Party Imports.
from pydantic import JsonValue

# First Party Imports.
from crawler.cloud.civo.enums import CivoPriceOption, CivoPricingField, CivoPricingGroup
from crawler.cloud.civo.price_fields import CivoPriceFields
from models.cloud.prices.price_field_check import RawValue

type RowPrices = List[Tuple[CivoPriceOption, Optional[Decimal], Optional[str]]]


class CivoFlightPrices:
    """Reader of the pricing data of the Civo pricing page (its Next.js flight data).

    Attributes:
        GROUP_IDS (ClassVar[Dict[str, str]]): The id of the former table of a family or a model, by name, for those
            whose id is not the slug of their name (`nvidia-h100-SXM` for `NVIDIA H100 SXM`).
        DATABASE_GROUP (ClassVar[str]): The name a database tier is grouped under, from its name.
        SLUG_BREAK (ClassVar[re.Pattern[str]]): The characters a slug replaces by a dash.
        CENT (ClassVar[Decimal]): The precision of a monthly price worked out from an hourly one.
        fields (CivoPriceFields): The builder of the fields of the prices.
        logger (Logger): The reader logger, the crawler one.

    Notes:
        The page renders its tables for one zone at a time, the hourly prices only and one commitment term: the
        whole price list is the object of the flight data holding the `zones`. Each zone lists its price groups
        (Kubernetes, compute, GPUs, Object Store, volumes, load balancers, databases, data transfer), typed by
        `CivoPricingGroup`. Only the default zone (the first, London, the one the page renders) is read, as the
        region-less prices of the former page.
        Each row is given the fields of the former tables of the page, so that the stored history goes on: its
        group is the former table id (`GROUP_IDS`, else the slug of its name, `<tier> databases` for a database
        tier), its section the slug of its group name, its plain cells those of the former table (the size and its
        GPUs joined by a space in the first cell of a GPU row, the count of additional nodes last in a database
        row) and its heading empty, as the former tables gave it.
        The page states the monthly price of a commitment as its hourly price times the hours of a month it
        states (`hoursPerMonth`), to the cent: it is worked out the same way, as is the monthly on-demand price of
        a GPU size which states none.
    """

    GROUP_IDS: ClassVar[Dict[str, str]] = {
        "Standard nodes": "kubernetes-standard-nodes",
        "Performance nodes": "kubernetes-performance-nodes",
        "CPU Optimized nodes": "kubernetes-cpu-nodes",
        "RAM Optimized nodes": "kubernetes-ram-nodes",
        "Standard compute": "compute-standard",
        "CPU Optimized compute": "compute-cpu",
        "Performance compute": "compute-performance",
        "RAM Optimized compute": "compute-ram-optimized",
        "NVIDIA H100 SXM": "nvidia-h100-SXM",
        "NVIDIA H200 SXM": "nvidia-h200-SXM",
    }
    DATABASE_GROUP: ClassVar[str] = "{} databases"
    SLUG_BREAK: ClassVar[re.Pattern[str]] = re.compile(r"[^a-z0-9]+")
    CENT: ClassVar[Decimal] = Decimal("0.01")

    def __init__(self, fields: CivoPriceFields, logger: Optional[Logger] = None) -> None:
        """Initialize the reader.

        Args:
            fields (CivoPriceFields): The builder of the fields of the prices.
            logger (Optional[Logger]): The crawler logger, a module logger by default.
        """
        self.fields = fields
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _slug(self, name: str) -> str:
        """Slug a name as the former table ids were, e.g. `nvidia-l40s-48gb` for `NVIDIA L40S 48GB`.

        Args:
            name (str): The name.

        Returns:
            str: Its slug.
        """
        return self.SLUG_BREAK.sub("-", name.casefold()).strip("-")

    def _objects(self, value: JsonValue) -> List[Dict[str, JsonValue]]:
        """Read a JSON value expected to be a list of objects.

        Args:
            value (JsonValue): The JSON value.

        Returns:
            List[Dict[str, JsonValue]]: Its objects, empty when the value is not a list.
        """
        return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []

    def _text(self, value: JsonValue) -> str:
        """Read a JSON value expected to be a text or a count.

        Args:
            value (JsonValue): The JSON value.

        Returns:
            str: The text, the count written out, empty for another value.
        """
        if isinstance(value, bool):
            return ""
        return value if isinstance(value, str) else str(value) if isinstance(value, int) else ""

    def _amount(self, value: JsonValue) -> Optional[Decimal]:
        """Read a JSON price.

        Args:
            value (JsonValue): The JSON value, e.g. `1.5e-05`.

        Returns:
            Optional[Decimal]: The price, `None` when not stated (`null`).
        """
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return Decimal(str(value))

    def _monthly(self, hourly: Optional[Decimal], hours: Optional[Decimal]) -> Optional[Decimal]:
        """Work out a monthly price from an hourly one, as the page does.

        Args:
            hourly (Optional[Decimal]): The hourly price, if stated.
            hours (Optional[Decimal]): The hours of a month the page states, if any.

        Returns:
            Optional[Decimal]: The monthly price to the cent, `None` without hourly price or hours.
        """
        if hourly is None or hours is None:
            return None
        return (hourly * hours).quantize(self.CENT, rounding=ROUND_HALF_UP)

    def _group(self, name: str) -> str:
        """Get the id of the former table of a family or a model.

        Args:
            name (str): Its name.

        Returns:
            str: The id, e.g. `kubernetes-cpu-nodes` for `CPU Optimized nodes`.
        """
        return self.GROUP_IDS.get(name, self._slug(name))

    def _row_fields(
        self, section: str, group: str, plain: List[str], specs: Dict[str, RawValue], prices: RowPrices
    ) -> Iterator[Dict[str, RawValue]]:
        """Build the fields of the prices of a row.

        Args:
            section (str): The section of the row.
            group (str): The group of the row.
            plain (List[str]): The cells of the row which are not prices.
            specs (Dict[str, RawValue]): Its hardware.
            prices (RowPrices): Its prices: the option, the amount (`None` when not stated) and the commitment term.

        Yields:
            Dict[str, RawValue]: The fields of each stated price.
        """
        row = self.fields.row(section, group, plain, "", specs)
        for option, amount, term in prices:
            if amount is None:
                self.logger.debug("The Civo %s %s price of %s is not stated, skipped.", option.value, term, group)
                continue
            yield self.fields.price(row, group, plain, option, amount, term)

    def _node_fields(self, section: str, group: Dict[str, JsonValue]) -> Iterator[Dict[str, RawValue]]:
        """Read the prices of a node group: each size of each family, hourly and monthly.

        Args:
            section (str): The section of the group.
            group (Dict[str, JsonValue]): The group.

        Yields:
            Dict[str, RawValue]: The fields of each price.
        """
        for family in self._objects(group.get(CivoPricingField.FAMILIES)):
            name = self._group(self._text(family.get(CivoPricingField.NAME)))
            for size in self._objects(family.get(CivoPricingField.SIZES)):
                cpu, ram, storage = (
                    self._text(size.get(key))
                    for key in (CivoPricingField.CPU, CivoPricingField.RAM, CivoPricingField.STORAGE)
                )
                yield from self._row_fields(
                    section,
                    name,
                    [
                        self._text(size.get(CivoPricingField.SIZE)),
                        ram,
                        cpu,
                        storage,
                        self._text(size.get(CivoPricingField.DATA_TRANSFER)),
                    ],
                    self.fields.specs(cpu, ram, storage),
                    [
                        (CivoPriceOption.HOURLY, self._amount(size.get(CivoPricingField.HOURLY)), None),
                        (CivoPriceOption.MONTHLY, self._amount(size.get(CivoPricingField.MONTHLY)), None),
                    ],
                )

    def _gpu_fields(
        self, section: str, group: Dict[str, JsonValue], hours: Optional[Decimal]
    ) -> Iterator[Dict[str, RawValue]]:
        """Read the prices of the GPU group: each size of each model, on demand and per commitment term.

        Args:
            section (str): The section of the group.
            group (Dict[str, JsonValue]): The group.
            hours (Optional[Decimal]): The hours of a month the page states, if any.

        Yields:
            Dict[str, RawValue]: The fields of each stated price.
        """
        terms_value = group.get(CivoPricingField.COMMITMENT_TERMS)
        terms = [self._text(term) for term in terms_value] if isinstance(terms_value, list) else []
        for model in self._objects(group.get(CivoPricingField.MODELS)):
            name = self._group(self._text(model.get(CivoPricingField.NAME)))
            for size in self._objects(model.get(CivoPricingField.SIZES)):
                vcpu, ram, storage = (
                    self._text(size.get(key))
                    for key in (CivoPricingField.VCPU, CivoPricingField.RAM, CivoPricingField.STORAGE)
                )
                label = f"{self._text(size.get(CivoPricingField.SIZE))} {self._text(size.get(CivoPricingField.CONFIG))}"
                hourly = self._amount(size.get(CivoPricingField.ON_DEMAND))
                monthly = self._amount(size.get(CivoPricingField.ON_DEMAND_MONTHLY))
                commitment = size.get(CivoPricingField.COMMITMENT)
                committed = commitment if isinstance(commitment, dict) else {}
                prices: RowPrices = [
                    (CivoPriceOption.HOURLY, hourly, None),
                    (CivoPriceOption.MONTHLY, monthly if monthly is not None else self._monthly(hourly, hours), None),
                ]
                for term in terms:
                    amount = self._amount(committed.get(term))
                    prices.append((CivoPriceOption.HOURLY, amount, term))
                    prices.append((CivoPriceOption.MONTHLY, self._monthly(amount, hours), term))
                yield from self._row_fields(
                    section,
                    name,
                    [label.strip(), ram, vcpu, storage, self._text(size.get(CivoPricingField.DATA_TRANSFER))],
                    self.fields.specs(vcpu, ram, storage),
                    prices,
                )

    def _database_fields(self, section: str, group: Dict[str, JsonValue]) -> Iterator[Dict[str, RawValue]]:
        """Read the prices of the database group: each size of each tier, by count of additional nodes.

        Args:
            section (str): The section of the group.
            group (Dict[str, JsonValue]): The group.

        Yields:
            Dict[str, RawValue]: The fields of each price.
        """
        for tier in self._objects(group.get(CivoPricingField.TIERS)):
            name = self._slug(self.DATABASE_GROUP.format(self._text(tier.get(CivoPricingField.NAME))))
            for size in self._objects(tier.get(CivoPricingField.SIZES)):
                cpu, ram, storage = (
                    self._text(size.get(key))
                    for key in (CivoPricingField.CPU, CivoPricingField.RAM, CivoPricingField.STORAGE)
                )
                yield from self._row_fields(
                    section,
                    name,
                    [ram, cpu, storage, self._text(size.get(CivoPricingField.ADDITIONAL_NODES))],
                    self.fields.specs(cpu, ram, storage),
                    [
                        (CivoPriceOption.HOURLY, self._amount(size.get(CivoPricingField.HOURLY)), None),
                        (CivoPriceOption.MONTHLY, self._amount(size.get(CivoPricingField.MONTHLY)), None),
                    ],
                )

    def _flat_fields(self, section: str, group: Dict[str, JsonValue]) -> Iterator[Dict[str, RawValue]]:
        """Read the prices of a flat rate group, per GiB for a storage.

        Args:
            section (str): The section of the group.
            group (Dict[str, JsonValue]): The group.

        Yields:
            Dict[str, RawValue]: The hourly and the monthly price.
        """
        unit = self._text(group.get(CivoPricingField.UNIT))
        yield from self._row_fields(
            section,
            section,
            [unit],
            self.fields.specs(storage=unit) if self.fields.is_per_gib(unit) else {},
            [
                (CivoPriceOption.HOURLY, self._amount(group.get(CivoPricingField.HOURLY)), None),
                (CivoPriceOption.MONTHLY, self._amount(group.get(CivoPricingField.MONTHLY)), None),
            ],
        )

    def _static_fields(self, section: str, group: Dict[str, JsonValue]) -> Iterator[Dict[str, RawValue]]:
        """Read the free rows of a static group (the data transfer).

        Args:
            section (str): The section of the group.
            group (Dict[str, JsonValue]): The group.

        Yields:
            Dict[str, RawValue]: The fields of each free row.
        """
        for line in self._objects(group.get(CivoPricingField.TYPES)):
            name, price = self._text(line.get(CivoPricingField.TYPE)), self._text(line.get(CivoPricingField.PRICE))
            if not self.fields.is_free(price):
                self.logger.warning("The Civo %s row %r is priced %r, not free: skipped.", section, name, price)
                continue
            yield self.fields.free(self.fields.row(section, section, [name, price], "", {}), section, name)

    def _group_fields(self, group: Dict[str, JsonValue], hours: Optional[Decimal]) -> Iterator[Dict[str, RawValue]]:
        """Read the prices of a price group of the default zone.

        Args:
            group (Dict[str, JsonValue]): The group.
            hours (Optional[Decimal]): The hours of a month the page states, if any.

        Yields:
            Dict[str, RawValue]: The fields of each price of the group.
        """
        section = self._slug(self._text(group.get(CivoPricingField.NAME)))
        kind = self._text(group.get(CivoPricingField.TYPE))
        match kind:
            case CivoPricingGroup.NODE_TABLE:
                yield from self._node_fields(section, group)
            case CivoPricingGroup.GPU_TABLE:
                yield from self._gpu_fields(section, group, hours)
            case CivoPricingGroup.DB_TABLE:
                yield from self._database_fields(section, group)
            case CivoPricingGroup.FLAT_RATE:
                yield from self._flat_fields(section, group)
            case CivoPricingGroup.STATIC:
                yield from self._static_fields(section, group)
            case _:
                self.logger.warning("The Civo price group %r is of the unknown kind %r: skipped.", section, kind)

    ############################
    # Publicly Exposed Methods #
    ############################

    def slug(self, name: str) -> str:
        """Slug a name as the former table ids were, e.g. `nvidia-l40s-48gb` for `NVIDIA L40S 48GB`.

        Args:
            name (str): The name.

        Returns:
            str: Its slug.
        """
        return self._slug(name)

    def prices(self, pricing: Dict[str, JsonValue]) -> Iterator[Dict[str, RawValue]]:
        """Read the prices of the default zone of the pricing data.

        Args:
            pricing (Dict[str, JsonValue]): The object of the flight data holding the `zones`.

        Yields:
            Dict[str, RawValue]: The raw fields of each stated price of the default zone.
        """
        zones = self._objects(pricing.get(CivoPricingField.ZONES))
        if not zones:
            self.logger.warning("The Civo pricing data lists no zone.")
            return
        hours = self._amount(pricing.get(CivoPricingField.HOURS_PER_MONTH))
        if hours is None:
            self.logger.warning("The Civo pricing data states no hours per month: no monthly commitment price.")
        groups = self._objects(zones[0].get(CivoPricingField.GROUPS))
        self.logger.info("Reading the %d Civo price groups of the default zone (of %d).", len(groups), len(zones))
        for group in groups:
            yield from self._group_fields(group, hours)
