from __future__ import annotations

# Standard Library Imports.
import html
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# Third Party Imports.
from PyQt6.QtWidgets import QTabWidget, QTextBrowser

# First Party Imports.
from gui.analysis.prices.compare.lever_notes import LeverNotes
from gui.theme import Theme
from models.cloud.enums import CloudProvider
from models.pricing.compare.line import CompareLine
from models.pricing.compare.region_choice import RegionChoice
from models.pricing.compare.result import CompareResult
from models.pricing.enums import GrowthGap, IndicatorTone, PriceIndicator, PriceValueMode
from models.pricing.growth.line import GrowthLine
from models.pricing.help.pricing_help import PricingHelp
from models.pricing.optimise.configuration import Configuration


class ProviderNotes(QTabWidget):
    """The details of a comparison, readable: a ranking, then a tab per provider, then the providers left out.

    Attributes:
        GAPS (ClassVar[Dict[GrowthGap, str]]): What each reason of a month without cost means.
        theme (Theme): The application theme.
        help (PricingHelp): The definitions (the colour of the reference index).
        levers (LeverNotes): Writes what the FinOps levers did (an optimisation).
        logger (Logger): The notes logger.

    Notes:
        - Ranking: each provider drawn, cheapest first, with its latest value and the regions priced.
        - A provider's tab: the regions chosen (distance, zones, opening), its latest value and history, the cost of
          each item with its share, what the free tiers saved, and for a growth scenario the months without cost
          grouped by reason, then the notes naming it.
        - Not compared: each provider without line, and why.
        - An optimisation adds a "FinOps levers" tab (a matrix of the providers and the levers, the data missing
          as warnings) and, in each provider's tab, what each lever saved, was available, or lacked.
    """

    GAPS: ClassVar[Dict[GrowthGap, str]] = {
        GrowthGap.NOT_LAUNCHED: "a service of the stage was not launched yet at the provider",
        GrowthGap.REGION_NOT_OPEN: "no region allowed was open yet",
        GrowthGap.NOT_ARCHIVED: "the service existed, but no price of those months is stored",
        GrowthGap.NOT_PRICED: "an item of the stage has no price at the provider",
        GrowthGap.NOT_ELIGIBLE: "no region of the provider meets the residency rule or the redundancy",
    }

    def __init__(self, theme: Theme, help_texts: PricingHelp, logger: Optional[Logger] = None) -> None:
        """Build the notes, empty.

        Args:
            theme (Theme): The application theme.
            help_texts (PricingHelp): The definitions.
            logger (Optional[Logger]): The notes logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.theme, self.help = theme, help_texts
        self.levers = LeverNotes(theme, help_texts)
        self.setDocumentMode(True)
        self.setUsesScrollButtons(True)
        self.setMinimumHeight(240)
        self._page("Ranking", "<p>Compare to see the details of each provider.</p>")
        self.logger.debug("Provider notes built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _page(self, title: str, body: str) -> None:
        """Add a tab of rich text.

        Args:
            title (str): The tab title.
            body (str): Its rich text.
        """
        page = QTextBrowser()
        page.setOpenExternalLinks(True)
        page.setHtml(f"<div style='font-size:11pt; line-height:140%'>{body}</div>")
        self.addTab(page, title)

    def _name(self, provider: CloudProvider) -> str:
        """Get a provider's display name.

        Args:
            provider (CloudProvider): The provider.

        Returns:
            str: Its name.
        """
        return self.theme.PROVIDER_LABELS.get(provider, provider.value)

    def _value(self, value: Optional[float], result: CompareResult) -> str:
        """Print a value with its unit.

        Args:
            value (Optional[float]): The value.
            result (CompareResult): The comparison (its unit, and whether it is the reference index).

        Returns:
            str: E.g. `148.00 $/month`, `62.0 (index)`, `-` without value.
        """
        if value is None:
            return "-"
        if result.value_mode == PriceValueMode.REFERENCE_INDEX:
            return f"{value:,.1f} ({result.unit})"
        return f"{value:,.2f} {result.unit}"

    def _tone(self, value: Optional[float], result: CompareResult) -> str:
        """Get the colour of a latest value (on the reference index's scale, else the text's).

        Args:
            value (Optional[float]): The value.
            result (CompareResult): The comparison.

        Returns:
            str: The colour.
        """
        definition = self.help.indicator(PriceIndicator.REFERENCE_INDEX.value)
        if result.value_mode != PriceValueMode.REFERENCE_INDEX or definition is None or value is None:
            return self.theme.TEXT
        return self.theme.TONE_COLORS[definition.tone(value)]

    def _region(self, choice: Optional[RegionChoice]) -> str:
        """Describe the regions chosen at a provider.

        Args:
            choice (Optional[RegionChoice]): The choice.

        Returns:
            str: The rich text.
        """
        if choice is None:
            return "<p><b>Regions:</b> every region read.</p>"
        if not choice.eligible():
            bad = self.theme.TONE_COLORS[IndicatorTone.BAD]
            return f"<p style='color:{bad}'><b>Not eligible:</b> {html.escape(choice.reason)}</p>"
        facts = [f"{choice.zones} availability zone{'s' if choice.zones > 1 else ''}"]
        if choice.distance_km is not None:
            facts.insert(0, f"{choice.distance_km:,.0f} km from the company")
        if choice.opened:
            facts.append(f"opened {choice.opened}")
        if choice.overridden:
            facts.append("picked by hand")
        details = f"<span style='color:{self.theme.TEXT_MUTED}'>{' · '.join(facts)}</span>"
        return f"<p><b>Regions:</b> {html.escape(choice.label)}<br>{details}</p>"

    def _breakdown(self, line: CompareLine, unit: str) -> str:
        """Write the cost of each item of a line.

        Args:
            line (CompareLine): The line.
            unit (str): The unit of its values.

        Returns:
            str: A table, empty without breakdown.
        """
        if not line.breakdown:
            return ""
        total = sum(amount for _, amount in line.breakdown) or 1.0
        rows = "".join(
            f"<tr><td>{html.escape(label)}</td><td align='right'>{amount:,.2f}</td>"
            f"<td align='right' style='color:{self.theme.TEXT_MUTED}'>{amount / total:.0%}</td></tr>"
            for label, amount in sorted(line.breakdown, key=lambda pair: -pair[1])
        )
        return (
            f"<p><b>Cost of each item</b> (latest month, US dollars a month)</p>"
            f"<table cellspacing='0' cellpadding='4'><tr><th align='left'>Item</th><th>Cost</th><th>Share</th></tr>"
            f"{rows}</table>"
        )

    def _growth(self, line: Optional[GrowthLine]) -> str:
        """Write what a growth scenario cost at a provider, and its months without cost.

        Args:
            line (Optional[GrowthLine]): The scenario at the provider.

        Returns:
            str: The rich text, empty outside a growth scenario.
        """
        if line is None:
            return ""
        spent = line.cumulative[-1][1] if line.cumulative else 0.0
        parts = [
            f"<p><b>Growth scenario:</b> {len(line.monthly)} months costed, {spent:,.0f} USD spent, "
            f"{line.free_saved:,.0f} USD saved by the free tiers and credits"
            + (f", priced at the latest prices from {line.projected_from:%Y-%m}" if line.projected_from else "")
            + ".</p>"
        ]
        grouped: Dict[GrowthGap, List[str]] = {}
        for month, gap in line.gaps:
            grouped.setdefault(gap, []).append(f"{month:%Y-%m}")
        if grouped:
            items = "".join(
                f"<li><b>{len(months)} months</b> ({months[0]} to {months[-1]}): {self.GAPS[gap]}</li>"
                for gap, months in grouped.items()
            )
            parts.append(f"<p><b>Months without cost</b></p><ul>{items}</ul>")
        return "".join(parts)

    def _why(self, provider: CloudProvider, choice: Optional[RegionChoice], result: CompareResult) -> str:
        """Say why a provider is not compared.

        Args:
            provider (CloudProvider): The provider.
            choice (Optional[RegionChoice]): Its regions chosen, if any.
            result (CompareResult): The comparison.

        Returns:
            str: Its reason, else the notes naming it, else that no price matched.
        """
        notes = [note.split(": ", 1)[-1] for note in result.notes if note.startswith(f"{provider.value}:")]
        return (
            (choice.reason if choice and choice.reason else "") or " ".join(notes) or "no price matches the comparison"
        )

    def _gap(self, gap: float) -> str:
        """Print a configuration's gap to the best, in the colour of its reading.

        Args:
            gap (float): The gap (0.12 is 12 % dearer).

        Returns:
            str: The rich text.
        """
        definition = self.help.indicator(PriceIndicator.CONFIGURATION_GAP.value)
        color = self.theme.TONE_COLORS[definition.tone(gap)] if definition else self.theme.TEXT
        return f"<span style='color:{color}'>{gap:+.0%}</span>"

    def _items(self, configuration: Configuration) -> str:
        """Write the offer of each item of a configuration.

        Args:
            configuration (Configuration): The configuration.

        Returns:
            str: A table: item, offer, region, model, quantity, unit price and cost.
        """
        good = self.theme.TONE_COLORS[IndicatorTone.GOOD]
        rows = "".join(
            f"<tr><td>{html.escape(item.label)}</td><td><b>{html.escape(item.offer)}</b>"
            f"<br><span style='color:{self.theme.TEXT_MUTED}'>{html.escape(item.service)}</span></td>"
            f"<td>{html.escape(item.region)}</td><td>{html.escape(item.model)}</td>"
            f"<td align='right'>{item.quantity:,.2f} {html.escape(item.unit)}</td>"
            f"<td align='right'>{item.unit_usd:,.4f}</td><td align='right'>{item.cost_usd:,.2f}</td>"
            f"<td style='color:{good}'>{html.escape(', '.join(lever.value for lever in item.levers))}"
            f"{f' (-{item.saved():,.2f})' if item.saved() > 0 else ''}</td></tr>"
            for item in configuration.items
        )
        return (
            "<table cellspacing='0' cellpadding='4'><tr><th align='left'>Item</th><th align='left'>Offer</th>"
            "<th align='left'>Region</th><th align='left'>Model</th><th>Quantity a month</th><th>Unit $</th>"
            f"<th>$ a month</th><th align='left'>Levers (saved)</th></tr>{rows}</table>"
        )

    def _ranking(self, result: CompareResult, ranked: List[Tuple[CompareLine, Optional[float]]]) -> str:
        """Write the ranking of the providers drawn.

        Args:
            result (CompareResult): The comparison.
            ranked (List[Tuple[CompareLine, Optional[float]]]): Each line and its latest value, cheapest first.

        Returns:
            str: The rich text.
        """
        rows = "".join(
            f"<tr><td align='right'>{rank}</td><td><b>{html.escape(self._name(line.provider))}</b>"
            f"{' · ' + html.escape(line.region) if line.region else ''}{' (projected)' if line.dashed else ''}</td>"
            f"<td align='right' style='color:{self._tone(value, result)}'>{self._value(value, result)}</td></tr>"
            for rank, (line, value) in enumerate(ranked, start=1)
        )
        reference = f" Reference: {self._name(result.reference)} = 100." if result.reference else ""
        return (
            f"<p><b>{len(ranked)} lines, cheapest first</b> (latest value).{reference}</p>"
            f"<table cellspacing='0' cellpadding='4'><tr><th>#</th><th align='left'>Provider</th><th>Latest</th></tr>"
            f"{rows}</table>"
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_result(self, result: CompareResult) -> None:
        """Show the details of a comparison.

        Args:
            result (CompareResult): The comparison.
        """
        while self.count():
            widget = self.widget(0)
            self.removeTab(0)
            if widget is not None:
                widget.deleteLater()
        choices = {choice.provider: choice for choice in result.choices}
        growth = {line.provider: line for line in result.growth}
        ranked = sorted(
            ((line, line.points[-1][1] if line.points else None) for line in result.lines),
            key=lambda pair: (pair[1] is None, pair[1] or 0.0),
        )
        self._page("Ranking", self._ranking(result, ranked))
        drawn: List[CloudProvider] = []
        for line, value in ranked:
            if line.provider in drawn or line.dashed:
                continue
            drawn.append(line.provider)
            mine = [note for note in result.notes if note.startswith(f"{line.provider.value}:")]
            body = (
                f"<h3>{html.escape(self._name(line.provider))}</h3>{self._region(choices.get(line.provider))}"
                f"<p><b>Latest value:</b> <span style='color:{self._tone(value, result)}'>"
                f"{self._value(value, result)}</span>"
                + (f" · since {line.points[0][0]:%Y-%m} ({len(line.points)} points)" if line.points else "")
                + "</p>"
                + (f"<p>{html.escape(line.note)}</p>" if line.note else "")
                + self._breakdown(line, result.unit)
                + self._growth(growth.get(line.provider))
                + (
                    "<p><b>Notes</b></p><ul>" + "".join(f"<li>{html.escape(note)}</li>" for note in mine) + "</ul>"
                    if mine
                    else ""
                )
            )
            title = self._name(line.provider) if value is None else f"{self._name(line.provider)} · {value:,.0f}"
            self._page(title, body)
        named = [
            provider
            for provider in CloudProvider
            if any(note.startswith(f"{provider.value}:") for note in result.notes)
        ]
        left = [provider for provider in [*choices, *named] if provider not in drawn]
        left = list(dict.fromkeys(left))
        general = [note for note in result.notes if not any(note.startswith(f"{p.value}:") for p in CloudProvider)]
        if left or general:
            items = "".join(
                f"<li><b>{html.escape(self._name(provider))}</b>: "
                f"{html.escape(self._why(provider, choices.get(provider), result))}</li>"
                for provider in left
            )
            extra = "".join(f"<li>{html.escape(note)}</li>" for note in general)
            self._page(f"Not compared ({len(left)})", f"<ul>{items}{extra}</ul>")
        self.logger.info("Provider notes: %d providers drawn, %d left out.", len(drawn), len(left))

    def set_configurations(self, result: CompareResult) -> None:
        """Show the configurations of an optimisation: a ranking, then a tab per provider, then those left out.

        Args:
            result (CompareResult): The optimisation (its `configurations`).
        """
        while self.count():
            widget = self.widget(0)
            self.removeTab(0)
            if widget is not None:
                widget.deleteLater()
        by_provider: Dict[CloudProvider, List[Configuration]] = {}
        for configuration in result.configurations:
            by_provider.setdefault(configuration.provider, []).append(configuration)
        bests = sorted(
            (found[0] for found in by_provider.values() if found), key=lambda configuration: configuration.total_usd
        )
        rows = "".join(
            f"<tr><td align='right'>{rank}</td><td><b>{html.escape(self._name(best.provider))}</b></td>"
            f"<td align='right'>{best.total_usd:,.2f} {html.escape(result.unit)}</td>"
            f"<td>{html.escape(best.method.value)}</td></tr>"
            for rank, best in enumerate(bests, 1)
        )
        self._page(
            "Ranking",
            f"<p><b>The best set of services of each provider</b>, cheapest first (list prices).</p>"
            f"<table cellspacing='0' cellpadding='4'><tr><th>#</th><th align='left'>Provider</th><th>Best</th>"
            f"<th align='left'>Method</th></tr>{rows}</table>",
        )
        if result.coverage:
            self._page("FinOps levers", self.levers.matrix(result, bests))
        for best in bests:
            found = by_provider[best.provider]
            alternatives = "".join(
                f"<tr><td align='right'>#{configuration.rank}</td><td>{html.escape(configuration.kind.value)}</td>"
                f"<td align='right'>{configuration.total_usd:,.2f}</td>"
                f"<td align='right'>{self._gap(configuration.gap)}</td>"
                f"<td>{html.escape(' · '.join(item.offer for item in configuration.items))}</td></tr>"
                for configuration in found[1:]
            )
            self._page(
                f"{self._name(best.provider)} · {best.total_usd:,.0f}",
                f"<h3>{html.escape(self._name(best.provider))}: {best.total_usd:,.2f} {html.escape(result.unit)}</h3>"
                f"<p><b>Best configuration</b> ({html.escape(best.method.value)})</p>{self._items(best)}"
                f"{self.levers.provider(result, best) if result.coverage else ''}"
                f"<p><b>Alternatives and spread</b> (gap to the best)</p><table cellspacing='0' cellpadding='4'>"
                f"<tr><th>Rank</th><th align='left'>Kind</th><th>$ a month</th><th>Gap</th><th align='left'>Offers</th>"
                f"</tr>{alternatives}</table>",
            )
        left = list(result.notes)
        if left:
            items = "".join(f"<li>{html.escape(note)}</li>" for note in left)
            self._page(f"Not optimised ({len(left)})", f"<ul>{items}</ul>")
        self.logger.info("Configuration notes: %d providers, %d notes.", len(bests), len(left))
