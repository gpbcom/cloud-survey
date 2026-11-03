from __future__ import annotations

from datetime import date
from typing import Dict, Optional
from unittest.mock import MagicMock

from pytestqt.qtbot import QtBot

from gui.analysis.financials.financials_panel import CompanyFinancialsPanel
from gui.theme import Theme
from models.companies.enums import (
    CompanyIndicator,
    FinancialGranularity,
    FinancialSource,
    IndicatorFamily,
    IndicatorUnit,
)
from models.companies.values.indicator_value import IndicatorValue
from storage.repositories.companies.financial_repository import Document, DocumentKey

YEAR = FinancialGranularity.YEAR


def panel(qtbot: QtBot) -> CompanyFinancialsPanel:
    built = CompanyFinancialsPanel(Theme(), MagicMock())
    qtbot.addWidget(built.figures_body)
    built.figures_body.resize(1200, 300)
    built.figures_body.show()
    return built


def point(
    company: str,
    year: int,
    value: float,
    currency: str = "USD",
    usd: Optional[float] = None,
    inputs: str = "edgar:us-gaap:NetIncomeLoss",
    indicator: CompanyIndicator = CompanyIndicator.NET_INCOME,
) -> IndicatorValue:
    return IndicatorValue(
        company=company,
        indicator=indicator,
        period_end=date(year, 12, 31),
        granularity=YEAR,
        value=value,
        unit=IndicatorUnit.CURRENCY,
        currency=currency,
        value_usd=usd if usd is not None else value,
        inputs=inputs,
    )


class TestCompanyFinancialsPanel:
    def test_the_companies_are_offered_to_the_chart(self, qtbot: QtBot) -> None:
        built = panel(qtbot)

        keys = {key for key, _, _ in built.choices}

        assert {"ibm", "microsoft", "amazon"} <= keys
        assert all(region for _, _, region in built.choices)
        assert built.message == ""

    def test_the_latest_values_name_their_basis_and_source(self, qtbot: QtBot) -> None:
        built = panel(qtbot)
        revenue = point("ibm", 1985, 50.0e9, inputs="reported:annual-report", indicator=CompanyIndicator.REVENUE)
        estimate = point("ibm", 1986, 52.0e9, inputs="revenue [reported:estimate]", indicator=CompanyIndicator.REVENUE)
        documents: Dict[DocumentKey, Document] = {
            ("ibm", "revenue", date(1985, 12, 31)): (FinancialSource.REPORTED, "https://example.com/ibm-1985.pdf", None)
        }
        built.generation = 1

        built._on_read(1, ([revenue, estimate], documents))
        rows = built.table.model_.rows

        assert rows[0][0] == "IBM"
        assert rows[0][3] == "50.00 bn"
        assert rows[0][6] == "researched"
        assert rows[1][6] == "estimate"
        assert built.table.model_.source(0) == "https://example.com/ibm-1985.pdf"

    def test_a_late_answer_is_dropped(self, qtbot: QtBot) -> None:
        built = panel(qtbot)
        built.generation = 2

        built._on_read(1, ([point("ibm", 2018, 1.0)], {}))

        assert built.table.model_.rows == []

    def test_the_figures_cover_the_families_of_the_indicators_drawn(self, qtbot: QtBot) -> None:
        built = panel(qtbot)

        members = built._members([CompanyIndicator.NET_INCOME, CompanyIndicator.ALTMAN_Z])
        built.show_figures(["ibm"], [CompanyIndicator.NET_INCOME, CompanyIndicator.ALTMAN_Z])

        assert CompanyIndicator.NET_MARGIN in members
        assert CompanyIndicator.PIOTROSKI_F in members, "the scores family of the Altman Z"
        assert built._family(CompanyIndicator.PIOTROSKI_F) is IndicatorFamily.SCORES
        assert built.loop.submit.called
        note = built.note.text()
        assert note.count("\n") == 1, "one explanation per indicator drawn"
        assert "Net income" in note
        assert "Altman" in note

    def test_nothing_drawn_reads_nothing(self, qtbot: QtBot) -> None:
        built = panel(qtbot)

        built.show_figures([], [CompanyIndicator.NET_INCOME])

        assert not built.loop.submit.called
        assert built.table.model_.rows == []
