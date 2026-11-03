from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import List
from unittest.mock import AsyncMock, patch

import pytest

from models.cloud.enums import CloudProvider, PriceUnit
from models.pricing.benchmark.prices.price_match import PriceMatch
from models.pricing.benchmark.prices.reference_price import ReferencePrice
from models.pricing.benchmark.prices.stored_item_price import StoredItemPrice
from models.pricing.benchmark.results.benchmark_report import BenchmarkReport
from models.pricing.benchmark.results.source_benchmark import SourceBenchmark
from models.pricing.enums import BenchmarkKind, BenchmarkSource, BenchmarkStatus, MatchVerdict
from scripts.benchmark.benchmark_prices import PriceBenchmarkCli

CONTRIBUTION = "# Contribution\n\n<!-- benchmark:summary:start -->\nold\n<!-- benchmark:summary:end -->\n\nVerdict.\n"


def report(status: BenchmarkStatus = BenchmarkStatus.OK) -> BenchmarkReport:
    reference = ReferencePrice(
        source=BenchmarkSource.AWS_PRICE_LIST,
        provider=CloudProvider.AWS,
        item="m5.large",
        region="us-east-1",
        unit=PriceUnit.HOUR,
        price=Decimal("0.096"),
        currency="USD",
    )
    stored = StoredItemPrice(
        provider=CloudProvider.AWS,
        item="m5.large",
        region="us-east-1",
        price=Decimal("0.096"),
        currency="USD",
        sku_key="RATE.CODE",
        source_kind="api",
    )
    match = PriceMatch(
        reference=reference, stored=stored, ours=Decimal("0.096"), difference_pct=Decimal(0), verdict=MatchVerdict.SAME
    )
    summary = SourceBenchmark(
        source=BenchmarkSource.AWS_PRICE_LIST,
        title="AWS Price List bulk files",
        kind=BenchmarkKind.OFFICIAL,
        status=status,
        reason="" if status is BenchmarkStatus.OK else "HTTP 503",
        references=1,
        matched=1,
        same=1,
        median_abs_pct=Decimal(0),
    )
    return BenchmarkReport(day=date(2026, 11, 3), sources=[summary], matches=[match])


def run(tmp_path: Path, result: BenchmarkReport, extra: List[str]) -> int:
    with patch.object(PriceBenchmarkCli, "_run", AsyncMock(return_value=result)):
        return PriceBenchmarkCli().parse(
            [
                "--csv",
                str(tmp_path / "prices.csv"),
                "--report",
                str(tmp_path / "price-benchmark.md"),
                "--contribution",
                str(tmp_path / "contribution.md"),
                *extra,
            ]
        )


def test_the_csv_report_and_summary_are_written(tmp_path: Path) -> None:
    (tmp_path / "contribution.md").write_text(CONTRIBUTION, encoding="utf-8")

    code = run(tmp_path, report(), [])

    rows = list(csv.DictReader((tmp_path / "prices.csv").open(encoding="utf-8")))
    contribution = (tmp_path / "contribution.md").read_text(encoding="utf-8")
    assert code == 0
    assert [(row["item"], row["verdict"], row["stored_sku_key"], row["rebuilt"]) for row in rows] == [
        ("m5.large", "same", "RATE.CODE", "false")
    ]
    assert "| AWS Price List bulk files | official | compared | 1 | 1 | 1 | 0 | 0 | 0.00 % |" in (
        tmp_path / "price-benchmark.md"
    ).read_text(encoding="utf-8")
    assert "old" not in contribution
    assert "| AWS Price List bulk files | compared | 1 / 1 | 100% | 0.00 % |" in contribution
    assert contribution.endswith("<!-- benchmark:summary:end -->\n\nVerdict.\n")


def test_a_failed_source_or_missing_markers_end_in_an_error(tmp_path: Path) -> None:
    (tmp_path / "contribution.md").write_text(CONTRIBUTION, encoding="utf-8")
    assert run(tmp_path, report(BenchmarkStatus.FAILED), []) == 1

    (tmp_path / "contribution.md").write_text("# No markers\n", encoding="utf-8")
    assert run(tmp_path, report(), []) == 1
    assert (tmp_path / "contribution.md").read_text(encoding="utf-8") == "# No markers\n"


def test_no_docs_writes_the_csv_only(tmp_path: Path) -> None:
    assert run(tmp_path, report(), ["--no-docs"]) == 0
    assert (tmp_path / "prices.csv").is_file()
    assert not (tmp_path / "price-benchmark.md").exists()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", list(BenchmarkSource)),
        ("vantage, aws-price-list", [BenchmarkSource.VANTAGE, BenchmarkSource.AWS_PRICE_LIST]),
        ("vantage,unknown", [BenchmarkSource.VANTAGE]),
    ],
)
def test_the_sources_asked_are_read(text: str, expected: List[BenchmarkSource]) -> None:
    assert PriceBenchmarkCli()._selected(text) == expected
