from __future__ import annotations

# Standard Library Imports.
import html
import json
import re
from decimal import Decimal, InvalidOperation
from logging import Logger
from typing import Callable, ClassVar, Dict, Iterator, List, Optional, Tuple

# Third Party Imports.
from pydantic import JsonValue, TypeAdapter, ValidationError

# First Party Imports.
from crawler.cloud.alibaba.crawler import AlibabaCloudCrawler
from crawler.cloud.alibaba.enums import AlibabaBandwidthUnit
from crawler.cloud.base import PriceFields
from models.cloud.enums import PriceModel, PriceSourceKind, PriceTerm, PriceUnit
from models.cloud.prices.facts.service_price import ServicePrice

type PriceFactBuilder = Callable[[PriceFields], Optional[ServicePrice]]
type TableRows = List[List[str]]
type Period = Tuple[PriceUnit, PriceUnit, AlibabaBandwidthUnit]


class AliyunDetailReader:
    """Read the price tables the archived price pages of the Alibaba Cloud China site embed as JSON.

    Attributes:
        INSTANCE_CONFIG (ClassVar[re.Pattern[str]]): The script variable holding the instance tables
            (`var PRICE_ARRAY_CONFIG = [...]`), one entry per region, system and I/O optimization.
        TABLE_MODULE (ClassVar[re.Pattern[str]]): A hidden form field holding a module of tables (`<textarea
            class="schemaData">{...}</textarea>`, HTML-escaped): its title, and its tables by region.
        INSTANCE_TABLES (ClassVar[Tuple[str, ...]]): The fields of an instance entry holding a table.
        MODULE_TABLES (ClassVar[Tuple[str, ...]]): The fields of a region of a module holding a table.
        REGION_FIELD, SYSTEM_FIELD, IO_FIELD (ClassVar[str]): The fields of an entry naming its region (`name | code`),
            its system (`Windows | windows`) and whether its instances are I/O optimized (`"true"` or `"false"`).
        INFO_FIELD, TITLE_FIELD, REGIONS_FIELD (ClassVar[str]): The fields of a module naming its information, its
            title and its tables by region.
        FLAG (ClassVar[TypeAdapter[bool]]): Reads a flag written as a text.
        KEY_PREFIX (ClassVar[str]): The first part of every key: these are the China site's prices, in yuan, never
            those of the international price list the live crawl reads (same key shapes, without the prefix).
        CURRENCY (ClassVar[str]): The currency of the China site (`元`).
        LEGACY_ZONES (ClassVar[Dict[str, str]]): The region of each zone code the page names in place of its region.
        FAMILY_HEADER (ClassVar[re.Pattern[str]]): The first header of an instance table listing families (`规格族`),
            else its rows are the vCPU and memory of the first series.
        CORES (ClassVar[re.Pattern[str]]): The vCPUs of an instance (`2 核`).
        SIZE (ClassVar[re.Pattern[str]]): A size in GiB (`4GB` of memory, `40 GB` of disk).
        SERIES_ONE_TYPES (ClassVar[Dict[Tuple[int, int], str]]): The instance type of each vCPU and memory of the
            first series (listed without family).
        GENERATIONS (ClassVar[Dict[str, int]]): The generation of each family of the later series (the live price
            list's `ecs-2` and `ecs-3` groups).
        SIZE_NAMES (ClassVar[Dict[int, Dict[int, str]]]): The size name of each vCPU count, by generation.
        TINY (ClassVar[str]): The size name of the 1 vCPU, 1 GiB type of the second generation (`ecs.n1.tiny`).
        IO_GROUPS (ClassVar[Dict[bool, str]]): The group part naming whether an instance is I/O optimized.
        PERIODS (ClassVar[Tuple[Tuple[re.Pattern[str], PriceUnit, PriceUnit, AlibabaBandwidthUnit], ...]]): The words
            of a pay-as-you-go price (hourly) and of a monthly subscription, with the unit of an instance, of a disk
            and of a bandwidth price.
        TRAFFIC (ClassVar[re.Pattern[str]]): The unit of a price per GB of traffic.
        DISK_TITLE, BANDWIDTH_TITLE (ClassVar[re.Pattern[str]]): The title of a module of disk or bandwidth prices.
        DISK_USES (ClassVar[Tuple[Tuple[re.Pattern[str], str], ...]]): The use of a disk (system or data), the live
            price list's names.
        DISK_START (ClassVar[re.Pattern[str]]): The label of a disk's starting price (`40 GB起售价`).
        DISK_STEP (ClassVar[re.Pattern[str]]): The label of the price of each GB beyond the starting size (`步长`).
        DISK_CATEGORIES (ClassVar[Dict[str, str]]): The live price list's category of each disk type (spaces left
            out).
        MBPS_RANGE (ClassVar[re.Pattern[str]]): A bandwidth range (`1 - 5Mbps`).
        MBPS_ABOVE (ClassVar[re.Pattern[str]]): A bandwidth and above (`6Mbps 及以上`).
        MBPS (ClassVar[re.Pattern[str]]): A bandwidth (`3Mbps`) or a traffic quantity (`1GB`).
        FORMULA (ClassVar[re.Pattern[str]]): The price of each Mbps beyond a bandwidth (`112.5+ (n-5)*72`).
        FORMULA_ATTRIBUTE (ClassVar[str]): The attribute keeping such a formula.
        SPACES (ClassVar[re.Pattern[str]]): The spaces left out of a disk type.
        price_fact (PriceFactBuilder): Validates the fields of a price (the provider filled in), `None` when malformed.
        logger (Logger): The crawler logger.

    Notes:
        - The pages are the Alibaba Cloud China site's (`www.aliyun.com/price/detail/<product>`): their prices are
          in yuan, the series and families of the classic instances (`n1`, `n4`, `t1`...), while the live crawl reads
          the international price list, in dollars. The keys have the live shapes (`instances/{region}/{system}/
          {group}/{type}/{period}`, `disks/...`, `bandwidth/...`), its families, attributes, regions, systems and
          instance types, under `KEY_PREFIX`: the history of a live price never gets a yuan price of another list.
        - A monthly subscription (`包月`) is a monthly price without commitment and a pay-as-you-go price (`按量`) an
          hourly one, as in the live list (its period index: 0 hourly, 1 monthly).
        - A disk's starting price is the price of its starting size (`unit_factor` 40 for 40 GB), the price of
          each GB beyond starts there (`tier_start`). A bandwidth up to 5 Mbps is priced as a whole by the month, the
          Mbps beyond priced each (`tier_start` 5, the formula kept). By the hour each Mbps is priced in tiers.
        - The cells without price (`n/a`) are left out, as an entry or a module that is unreadable (logged).
    """

    INSTANCE_CONFIG: ClassVar[re.Pattern[str]] = re.compile(r"\bPRICE_ARRAY_CONFIG\s*=\s*")
    TABLE_MODULE: ClassVar[re.Pattern[str]] = re.compile(
        r"<textarea\b[^>]*\bclass=[\"']schemaData[\"'][^>]*>(.*?)</textarea>", re.S | re.I
    )
    INSTANCE_TABLES: ClassVar[Tuple[str, ...]] = ("firstTable", "secondTable", "thirdTable")
    MODULE_TABLES: ClassVar[Tuple[str, ...]] = (
        "firstTableWrap",
        "secondTableWrap",
        "thirdTableWrap",
        "fourthTableWrap",
    )
    REGION_FIELD: ClassVar[str] = "regions"
    SYSTEM_FIELD: ClassVar[str] = "images"
    IO_FIELD: ClassVar[str] = "ioCheckbox"
    INFO_FIELD: ClassVar[str] = "moduleinfo"
    TITLE_FIELD: ClassVar[str] = "title"
    REGIONS_FIELD: ClassVar[str] = "priceArray"
    FLAG: ClassVar[TypeAdapter[bool]] = TypeAdapter(bool)
    KEY_PREFIX: ClassVar[str] = "aliyun"
    CURRENCY: ClassVar[str] = "CNY"
    LEGACY_ZONES: ClassVar[Dict[str, str]] = {
        "cn-qingdao-cm5-a01": "cn-qingdao",
        "cn-beijing-btc-a01": "cn-beijing",
        "cn-hangzhou-dg-a01": "cn-hangzhou",
        "cn-shanghai-eu13-a01": "cn-shanghai",
        "cn-shenzhen-st3-a01": "cn-shenzhen",
        "cn-hongkong-am4-c04": "cn-hongkong",
        "ap-southeast-os30-a01": "ap-southeast-1",
        "us-west-ot7-a01": "us-west-1",
        "us-east-us44-a01": "us-east-1",
    }
    FAMILY_HEADER: ClassVar[re.Pattern[str]] = re.compile(r"规格族")
    CORES: ClassVar[re.Pattern[str]] = re.compile(r"(\d+(?:\.\d+)?)\s*核")
    SIZE: ClassVar[re.Pattern[str]] = re.compile(r"(\d+(?:\.\d+)?)\s*G", re.I)
    SERIES_ONE_TYPES: ClassVar[Dict[Tuple[int, int], str]] = {
        (1, 1): "ecs.t1.small",
        (1, 2): "ecs.s1.small",
        (1, 4): "ecs.s1.medium",
        (1, 8): "ecs.s1.large",
        (2, 2): "ecs.s2.small",
        (2, 4): "ecs.s2.large",
        (2, 8): "ecs.s2.xlarge",
        (2, 16): "ecs.s2.2xlarge",
        (4, 4): "ecs.s3.medium",
        (4, 8): "ecs.s3.large",
        (4, 16): "ecs.m1.medium",
        (4, 32): "ecs.m2.medium",
        (8, 8): "ecs.c1.small",
        (8, 16): "ecs.c1.large",
        (8, 32): "ecs.m1.xlarge",
        (8, 64): "ecs.m2.xlarge",
        (16, 16): "ecs.c2.medium",
        (16, 32): "ecs.c2.large",
        (16, 64): "ecs.c2.xlarge",
    }
    GENERATIONS: ClassVar[Dict[str, int]] = {
        "n1": 2,
        "n2": 2,
        "e3": 2,
        "sn1": 2,
        "sn2": 2,
        "n4": 3,
        "mn4": 3,
        "xn4": 3,
        "e4": 3,
    }
    SIZE_NAMES: ClassVar[Dict[int, Dict[int, str]]] = {
        2: {1: "small", 2: "medium", 4: "large", 8: "xlarge", 16: "3xlarge", 32: "7xlarge", 56: "13xlarge"},
        3: {1: "small", 2: "large", 4: "xlarge", 8: "2xlarge", 16: "4xlarge", 32: "8xlarge"},
    }
    TINY: ClassVar[str] = "tiny"
    IO_GROUPS: ClassVar[Dict[bool, str]] = {True: "io", False: "non-io"}
    PERIODS: ClassVar[Tuple[Tuple[re.Pattern[str], PriceUnit, PriceUnit, AlibabaBandwidthUnit], ...]] = (
        (re.compile(r"小时|按量|包量"), PriceUnit.HOUR, PriceUnit.GIB_HOUR, AlibabaBandwidthUnit.HOUR),
        (re.compile(r"包月|月"), PriceUnit.MONTH, PriceUnit.GIB_MONTH, AlibabaBandwidthUnit.MONTH),
    )
    TRAFFIC: ClassVar[re.Pattern[str]] = re.compile(r"GB", re.I)
    DISK_TITLE: ClassVar[re.Pattern[str]] = re.compile(r"磁盘|云盘")
    BANDWIDTH_TITLE: ClassVar[re.Pattern[str]] = re.compile(r"带宽")
    DISK_USES: ClassVar[Tuple[Tuple[re.Pattern[str], str], ...]] = (
        (re.compile(r"系统盘"), "system"),
        (re.compile(r"数据盘"), "data"),
    )
    DISK_START: ClassVar[re.Pattern[str]] = re.compile(r"起售")
    DISK_STEP: ClassVar[re.Pattern[str]] = re.compile(r"步长")
    DISK_CATEGORIES: ClassVar[Dict[str, str]] = {
        "普通云盘": "cloud",
        "高效云盘": "cloud_efficiency",
        "SSD云盘": "cloud_ssd",
        "本地SSD磁盘": "ephemeral_ssd",
        "本地SSD盘": "ephemeral_ssd",
    }
    MBPS_RANGE: ClassVar[re.Pattern[str]] = re.compile(r"(\d+)\s*-\s*(\d+)\s*Mbps", re.I)
    MBPS_ABOVE: ClassVar[re.Pattern[str]] = re.compile(r"(\d+)\s*Mbps\s*及以上", re.I)
    MBPS: ClassVar[re.Pattern[str]] = re.compile(r"(\d+)\s*(?:Mbps|GB)", re.I)
    FORMULA: ClassVar[re.Pattern[str]] = re.compile(r"\(\s*n\s*-\s*(\d+)\s*\)\s*\*\s*(\d+(?:\.\d+)?)")
    FORMULA_ATTRIBUTE: ClassVar[str] = "formula"
    SPACES: ClassVar[re.Pattern[str]] = re.compile(r"\s+")

    def __init__(self, price_fact: PriceFactBuilder, logger: Logger) -> None:
        """Initialize the reader.

        Args:
            price_fact (PriceFactBuilder): Validates the fields of a price (the crawler's `_price_fact`).
            logger (Logger): The crawler logger.
        """
        self.price_fact = price_fact
        self.logger = logger

    ############################
    # Internal Helpers Methods #
    ############################

    def _decoded(self, text: str, start: int, what: str) -> Optional[JsonValue]:
        """Decode the JSON value starting at a position of a text, whatever follows it.

        Args:
            text (str): The text.
            start (int): Where the value starts.
            what (str): What the value is, for the log.

        Returns:
            Optional[JsonValue]: The value, `None` when it is not readable JSON (logged).
        """
        try:
            value: JsonValue = json.JSONDecoder().raw_decode(text, start)[0]
        except json.JSONDecodeError as e:
            self.logger.warning("The Alibaba Cloud %s is unreadable: %s", what, e)
            return None
        return value

    def _rows(self, table: JsonValue) -> TableRows:
        """Read an embedded table: a list of rows, each an object of its cells by column number (`"1"`, `"2"`...).

        Args:
            table (JsonValue): The table.

        Returns:
            TableRows: Its rows, header first, each a list of its cell texts (spaces collapsed, "" for a missing one).
        """
        rows: TableRows = []
        for row in table if isinstance(table, list) else []:
            cells = row if isinstance(row, dict) else {}
            width = max((int(key) for key in cells if key.isdigit()), default=0)
            rows.append([" ".join(str(cells.get(str(column)) or "").split()) for column in range(1, width + 1)])
        return rows

    def _region(self, written: str) -> str:
        """Read the region of an entry, written `name | code`.

        Args:
            written (str): The region as written, e.g. `华北 1 (青岛) | cn-qingdao-cm5-a01`.

        Returns:
            str: Its region code, a zone code read as its region (`cn-qingdao`).
        """
        code = written.rpartition("|")[2].strip()
        return self.LEGACY_ZONES.get(code, code)

    def _number(self, pattern: re.Pattern[str], text: str) -> Optional[Decimal]:
        """Read the number a pattern finds in a text.

        Args:
            pattern (re.Pattern[str]): The pattern, the number its first group.
            text (str): The text.

        Returns:
            Optional[Decimal]: The number, `None` when the pattern finds none.
        """
        found = pattern.search(text)
        return Decimal(found.group(1)) if found else None

    def _amount(self, cell: str) -> Optional[Decimal]:
        """Read the amount of a price cell, written as a bare number.

        Args:
            cell (str): The cell.

        Returns:
            Optional[Decimal]: The amount, `None` for a cell without price (`n/a`).
        """
        try:
            amount = Decimal(cell)
        except InvalidOperation:
            self.logger.debug("The Alibaba Cloud price cell %r holds no amount.", cell)
            return None
        return amount if amount.is_finite() else None

    def _period(self, text: str) -> Optional[Period]:
        """Find the period of a price from its column header or its unit.

        Args:
            text (str): The header or the unit, e.g. `按量 (元/小时)`, `包月价格` or `元 / 1Mbps / 月`.

        Returns:
            Optional[Period]: The unit of an instance, a disk and a bandwidth price for the period, `None` when the
                text names none.
        """
        return next(
            ((unit, sized, bandwidth) for pattern, unit, sized, bandwidth in self.PERIODS if pattern.search(text)),
            None,
        )

    def _model(self, price: Decimal) -> PriceModel:
        """Name the pricing model of a price, as the live price list does.

        Args:
            price (Decimal): The price.

        Returns:
            PriceModel: `free` for a zero price, else `on-demand`.
        """
        return PriceModel.FREE if price == 0 else PriceModel.ON_DEMAND

    def _instance_type(self, family: Optional[str], vcpu: Decimal, memory: Decimal) -> Tuple[Optional[int], str]:
        """Name the generation and the instance type of a row of an instance table.

        Args:
            family (Optional[str]): Its family, `None` for the first series (listed by vCPU and memory).
            vcpu (Decimal): Its vCPUs.
            memory (Decimal): Its memory, in GiB.

        Returns:
            Tuple[Optional[int], str]: The generation (`None` for an unknown family), and the instance type as the
                live price list names it (`ecs.n1.tiny`), else the family and shape (`sn2-40c224g`) for a size the
                family has no name for.
        """
        cores, gib = (int(vcpu), int(memory)) if vcpu == int(vcpu) and memory == int(memory) else (0, 0)
        if family is None:
            return 1, self.SERIES_ONE_TYPES.get((cores, gib), f"{vcpu}c{memory}g")
        generation = self.GENERATIONS.get(family)
        size = self.SIZE_NAMES.get(generation or 0, {}).get(cores)
        if generation == 2 and cores == gib == 1:
            size = self.TINY
        return generation, f"ecs.{family}.{size}" if size else f"{family}-{vcpu}c{memory}g"

    def _instance_prices(self, entry: JsonValue, service: str, source: str) -> Iterator[ServicePrice]:
        """Read the instance prices of an entry of the instance tables: hourly and monthly, per type.

        Args:
            entry (JsonValue): The entry: its region, system, I/O optimization and tables.
            service (str): The service of the page.
            source (str): The page.

        Yields:
            ServicePrice: A price per instance type and period, keyed `instances/{region}/{system}/{group}/{type}/
                {period}` (under `KEY_PREFIX`).
        """
        fields = entry if isinstance(entry, dict) else {}
        region = self._region(str(fields.get(self.REGION_FIELD) or ""))
        system = str(fields.get(self.SYSTEM_FIELD) or "").rpartition("|")[2].strip().lower()
        try:
            optimized = self.FLAG.validate_python(fields.get(self.IO_FIELD))
        except ValidationError:
            self.logger.debug("The Alibaba Cloud I/O flag %r is unreadable: not optimized.", fields.get(self.IO_FIELD))
            optimized = False
        for name in self.INSTANCE_TABLES:
            rows = self._rows(fields.get(name))
            header = rows[0] if rows else []
            by_family = bool(header) and self.FAMILY_HEADER.search(header[0]) is not None
            columns = [(index, period) for index, text in enumerate(header) if (period := self._period(text))]
            for row in rows[1:]:
                spec = row[1] if by_family and len(row) > 1 else " ".join(row[:2])
                vcpu, memory = self._number(self.CORES, spec), self._number(self.SIZE, spec)
                if vcpu is None or memory is None:
                    self.logger.debug("The Alibaba Cloud instance row %r states no vCPU or memory.", row)
                    continue
                generation, instance = self._instance_type(row[0] if by_family else None, vcpu, memory)
                group = f"ecs-{generation}/{self.IO_GROUPS[optimized]}" if generation else self.IO_GROUPS[optimized]
                for index, (unit, _, _) in columns:
                    price = self._amount(row[index]) if index < len(row) else None
                    if price is None:
                        continue
                    position = next(
                        number
                        for number, (period_unit, months, _) in enumerate(AlibabaCloudCrawler.PERIODS)
                        if period_unit is unit and months == 1
                    )
                    fact = self.price_fact(
                        {
                            "sku_key": f"{self.KEY_PREFIX}/{AlibabaCloudCrawler.INSTANCES_KEY}/{region}/{system}/"
                            f"{group}/{instance}/{position}",
                            "service": service,
                            "family": AlibabaCloudCrawler.INSTANCES_KEY,
                            "region": region,
                            "instance_type": instance if instance.startswith("ecs.") else None,
                            "vcpu": vcpu,
                            "memory_gib": memory,
                            "os": system,
                            "attributes": {AlibabaCloudCrawler.GROUP_ATTRIBUTE: group},
                            "unit": unit,
                            "unit_raw": header[index],
                            "price": price,
                            "currency": self.CURRENCY,
                            "model": self._model(price),
                            "term": PriceTerm.NONE,
                            "source_url": source,
                            "source_kind": PriceSourceKind.WAYBACK,
                        }
                    )
                    if fact is not None:
                        yield fact

    def _disk_prices(self, region: str, rows: TableRows, service: str, source: str) -> Iterator[ServicePrice]:
        """Read a table of disk prices: monthly and hourly, per disk use, size and category.

        Args:
            region (str): The region of the table.
            rows (TableRows): The table: use, type, size, unit, then the monthly and pay-as-you-go prices.
            service (str): The service of the page.
            source (str): The page.

        Yields:
            ServicePrice: A price per use and size, category and period, keyed `disks/{region}/{use}{size}G/
                {category}/{period}` (under `KEY_PREFIX`), per its size.
        """
        header = rows[0] if rows else []
        columns = [(index, period) for index, text in enumerate(header) if (period := self._period(text))]
        starts: Dict[str, Decimal] = {}
        for row in rows[1:]:
            label, kind, spec = [*row, "", "", ""][:3]
            use = next((name for pattern, name in self.DISK_USES if pattern.search(label)), None)
            size = self._number(self.SIZE, spec)
            if use is None or size is None:
                self.logger.debug("The Alibaba Cloud disk row %r states no use or size.", row)
                continue
            if self.DISK_START.search(label):
                starts[use] = size
            tier = starts.get(use, Decimal(0)) if self.DISK_STEP.search(label) else Decimal(0)
            category = self.DISK_CATEGORIES.get(self.SPACES.sub("", kind), self.SPACES.sub("", kind))
            for index, (_, unit, _) in columns:
                price = self._amount(row[index]) if index < len(row) else None
                if price is None:
                    continue
                written = dict(AlibabaCloudCrawler.DISK_UNITS)[unit]
                fact = self.price_fact(
                    {
                        "sku_key": f"{self.KEY_PREFIX}/{AlibabaCloudCrawler.DISKS_KEY}/{region}/{use}{size}G/"
                        f"{category}/{written}",
                        "service": service,
                        "family": AlibabaCloudCrawler.DISKS_KEY,
                        "region": region,
                        "attributes": {
                            AlibabaCloudCrawler.CATEGORY_ATTRIBUTE: category,
                            AlibabaCloudCrawler.USE_ATTRIBUTE: use,
                        },
                        "unit": unit,
                        "unit_raw": f"{header[index]} / {spec}",
                        "unit_factor": size,
                        "price": price,
                        "currency": self.CURRENCY,
                        "model": self._model(price),
                        "term": PriceTerm.NONE,
                        "tier_start": tier,
                        "source_url": source,
                        "source_kind": PriceSourceKind.WAYBACK,
                    }
                )
                if fact is not None:
                    yield fact

    def _bandwidth_prices(self, region: str, rows: TableRows, service: str, source: str) -> Iterator[ServicePrice]:
        """Read a table of bandwidth prices: a fixed bandwidth by the month or the hour, and the traffic.

        Args:
            region (str): The region of the table.
            rows (TableRows): The table: billing method, bandwidth, unit and price.
            service (str): The service of the page.
            source (str): The page.

        Yields:
            ServicePrice: A price per unit and bandwidth, keyed `bandwidth/{region}/{unit}/{mbps}` (under
                `KEY_PREFIX`), a range or the Mbps beyond a bandwidth priced in tiers.
        """
        for row in rows[1:]:
            if len(row) < 4:
                continue
            spec, written, cell = row[1], row[2], row[3]
            period = self._period(written)
            kind = period[2] if period else AlibabaBandwidthUnit.GB if self.TRAFFIC.search(written) else None
            formula = self.FORMULA.search(cell)
            price = Decimal(formula.group(2)) if formula else self._amount(cell)
            ranged, above, plain = self.MBPS_RANGE.search(spec), self.MBPS_ABOVE.search(spec), self.MBPS.search(spec)
            if ranged:
                mbps, start, end = f"{ranged.group(1)}-{ranged.group(2)}", int(ranged.group(1)) - 1, ranged.group(2)
            elif above or formula:
                least = int(formula.group(1)) + 1 if formula else int(above.group(1)) if above else 1
                mbps, start, end = f"{least}+", least - 1, None
            else:
                mbps, start, end = (plain.group(1) if plain else ""), 0, None
            if kind is None or price is None or not mbps:
                self.logger.debug("The Alibaba Cloud bandwidth row %r is unreadable, skipped.", row)
                continue
            attributes: Dict[str, JsonValue] = {AlibabaCloudCrawler.MBPS_ATTRIBUTE: mbps}
            if formula:
                attributes[self.FORMULA_ATTRIBUTE] = cell
            fact = self.price_fact(
                {
                    "sku_key": f"{self.KEY_PREFIX}/{AlibabaCloudCrawler.BANDWIDTH_KEY}/{region}/{kind.value}/{mbps}",
                    "service": service,
                    "family": AlibabaCloudCrawler.BANDWIDTH_KEY,
                    "region": region,
                    "attributes": attributes,
                    "unit": AlibabaCloudCrawler.BANDWIDTH_UNITS[kind],
                    "unit_raw": written,
                    "price": price,
                    "currency": self.CURRENCY,
                    "model": self._model(price),
                    "term": PriceTerm.NONE,
                    "tier_start": Decimal(start),
                    "tier_end": Decimal(end) if end else None,
                    "source_url": source,
                    "source_kind": PriceSourceKind.WAYBACK,
                }
            )
            if fact is not None:
                yield fact

    def _module_prices(self, module: JsonValue, service: str, source: str) -> Iterator[ServicePrice]:
        """Read a module of tables: disk or bandwidth prices, by region.

        Args:
            module (JsonValue): The module: its information (title) and its tables by region.
            service (str): The service of the page.
            source (str): The page.

        Yields:
            ServicePrice: The prices of its tables (none for a module of another title, logged).
        """
        fields = module if isinstance(module, dict) else {}
        info = fields.get(self.INFO_FIELD)
        title = str((info if isinstance(info, dict) else {}).get(self.TITLE_FIELD) or "")
        disks, bandwidth = self.DISK_TITLE.search(title) is not None, self.BANDWIDTH_TITLE.search(title) is not None
        if not disks and not bandwidth:
            self.logger.info("The Alibaba Cloud table module %r is not a disk or bandwidth one: not read.", title)
            return
        regions = fields.get(self.REGIONS_FIELD)
        for tables in regions if isinstance(regions, list) else []:
            entry = tables if isinstance(tables, dict) else {}
            region = self._region(str(entry.get(self.REGION_FIELD) or ""))
            for name in self.MODULE_TABLES:
                rows = self._rows(entry.get(name))
                read = self._disk_prices if disks else self._bandwidth_prices
                yield from read(region, rows, service, source)

    ############################
    # Publicly Exposed Methods #
    ############################

    def prices(self, page: str, service: str, source: str) -> List[ServicePrice]:
        """Read the price tables a page embeds as JSON: its instance tables and its modules of tables.

        Args:
            page (str): The page.
            service (str): The service of the page.
            source (str): The page's URL.

        Returns:
            List[ServicePrice]: Its prices, none when it embeds no table (or none readable): a key read twice gets a
                `#n` suffix (logged).
        """
        configs = [self._decoded(page, found.end(), "instance table") for found in self.INSTANCE_CONFIG.finditer(page)]
        texts = [html.unescape(found.group(1)).strip() for found in self.TABLE_MODULE.finditer(page)]
        modules = [self._decoded(text, 0, "table module") for text in texts]
        facts: List[ServicePrice] = []
        for config in configs:
            for entry in config if isinstance(config, list) else []:
                facts.extend(self._instance_prices(entry, service, source))
        for module in modules:
            facts.extend(self._module_prices(module, service, source))
        seen: Dict[str, int] = {}
        for number, fact in enumerate(facts):
            count = seen.get(fact.sku_key, 0)
            seen[fact.sku_key] = count + 1
            if count:
                self.logger.warning(
                    "The Alibaba Cloud price %s is read %d times on %s.", fact.sku_key, count + 1, source
                )
                facts[number] = fact.model_copy(update={"sku_key": f"{fact.sku_key}#{count}"})
        if configs or modules:
            self.logger.info(
                "%d prices in the %d instance tables and %d table modules of %s.",
                len(facts),
                len(configs),
                len(modules),
                source,
            )
        return facts
