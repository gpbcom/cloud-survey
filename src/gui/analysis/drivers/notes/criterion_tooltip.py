from __future__ import annotations

# Standard Library Imports.
import html
from logging import Logger, getLogger
from typing import ClassVar, Dict, FrozenSet, List, Optional, Sequence

# First Party Imports.
from analytics.metrics.trends.trend_metric_bridge import TrendMetricBridge
from gui.theme import Theme
from models.cloud.enums import CloudProvider
from models.drivers.enums import DriverCard, DriverRole, DriverScope, DriverWarningKind, MetricFamily, ProviderMetric
from models.drivers.help.driver_help import DriverHelp
from models.drivers.metrics.metric_catalog import MetricCatalog
from models.drivers.metrics.metric_coverage import MetricCoverage


class CriterionTooltip:
    """Write the tooltips of the Rise drivers card: each criterion, choice and button.

    Attributes:
        COMPANY_FAMILIES (ClassVar[FrozenSet[MetricFamily]]): The families of the company financials (a figure per
            company, put in each quarter by the company rule).
        TREND_METRICS (ClassVar[FrozenSet[ProviderMetric]]): The metrics the trend charts' pipeline measures.
        theme (Theme): The application theme.
        catalog (MetricCatalog): The definitions of the criteria and the targets.
        help (DriverHelp): The explanations of the roles, the scales, the scopes and the warnings.
        coverage (Dict[ProviderMetric, MetricCoverage]): What the stored measures of each criterion cover, empty
            until read.
        logger (Logger): The writer logger.

    Notes:
        A criterion says what it measures, from where, transformed
        how and what is stored of it, the Run button
        what a run will compute with the parameters picked.
        Every text comes from `conf/metrics/metrics.yaml`
        (the definitions) and the `drivers` block of
        `conf/help.yaml` (the roles, the scales, the scopes, the warnings),
        the coverage from the stored `provider_metrics`.
        The definition card of the pickers (`definition`) is the long form of a criterion's tooltip.
    """

    COMPANY_FAMILIES: ClassVar[FrozenSet[MetricFamily]] = frozenset(
        {
            MetricFamily.SIZE,
            MetricFamily.PROFITABILITY,
            MetricFamily.LIQUIDITY,
            MetricFamily.SOLIDITY,
            MetricFamily.GROWTH,
            MetricFamily.SCORES,
            MetricFamily.RD_EFFORT,
            MetricFamily.RD_OUTPUT,
            MetricFamily.RD_EFFICIENCY,
            MetricFamily.PRIVATE,
        }
    )
    TREND_METRICS: ClassVar[FrozenSet[ProviderMetric]] = frozenset(TrendMetricBridge.METRICS.values())

    def __init__(
        self, theme: Theme, catalog: MetricCatalog, help_: DriverHelp, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the writer.

        Args:
            theme (Theme): The application theme.
            catalog (MetricCatalog): The definitions of the criteria and the targets.
            help_ (DriverHelp): The explanations.
            logger (Optional[Logger]): The writer logger.
        """
        self.theme, self.catalog, self.help = theme, catalog, help_
        self.logger = logger if logger else getLogger(__name__)
        self.coverage: Dict[ProviderMetric, MetricCoverage] = {}
        self.logger.debug("Criterion tooltips ready for %d metrics.", len(catalog.definitions))

    ############################
    # Internal Helpers Methods #
    ############################

    def _title(self, text: str) -> str:
        """Write the first line of a tooltip.

        Args:
            text (str): The title.

        Returns:
            str: The rich text line.
        """
        return f"<p style='margin:0'><b style='color:{self.theme.ACCENT}'>{html.escape(text)}</b></p>"

    def _stored(self, metric: ProviderMetric) -> str:
        """Say what is stored of a criterion.

        Args:
            metric (ProviderMetric): The criterion.

        Returns:
            str: The rich text paragraph.
        """
        stored = self.coverage.get(metric)
        if stored is None:
            return "<p><b>Stored:</b> nothing yet (crawl its source, or wait for the coverage to be read).</p>"
        sources = ", ".join(source.value for source in stored.sources)
        return (
            f"<p><b>Stored:</b> {stored.providers} providers, {stored.first} to {stored.last}, "
            f"{stored.observations} measures ({html.escape(sources)}).</p>"
        )

    def _transform(self, metric: ProviderMetric) -> str:
        """Say how a criterion is transformed before the statistics.

        Args:
            metric (ProviderMetric): The criterion.

        Returns:
            str: The explanation of its scale, empty without definition.
        """
        definition = self.catalog.get(metric)
        explained = self.help.choice(definition.scale.value) if definition is not None else None
        return explained.summary if explained is not None else ""

    def _period(self, metric: ProviderMetric) -> str:
        """Get how the value of a metric is put in a quarter.

        Args:
            metric (ProviderMetric): The metric.

        Returns:
            str: The key of its explanation in the `periods` help: `company`, `trends` or `quarterly`.
        """
        definition = self.catalog.get(metric)
        if definition is not None and definition.family in self.COMPANY_FAMILIES:
            return "company"
        return "trends" if metric in self.TREND_METRICS else "quarterly"

    def _reach(
        self, providers: Optional[List[CloudProvider]], start: Optional[str], end: Optional[str], dynamic: bool
    ) -> List[str]:
        """Say which providers and quarters a run reads, and whether it follows the correlations over time.

        Args:
            providers (Optional[List[CloudProvider]]): The providers picked, `None` for all of them.
            start (Optional[str]): The first quarter picked, `None` for the first one stored.
            end (Optional[str]): The last quarter picked, `None` for the latest one stored.
            dynamic (bool): Whether the dynamic mode is on.

        Returns:
            List[str]: The rich text paragraphs.
        """
        names = ", ".join(html.escape(self.theme.provider_label(provider)) for provider in providers or [])
        self.logger.debug("Reach of a run: providers %s, %s to %s, dynamic %s.", names or "all", start, end, dynamic)
        parts = [
            f"<p><b>Providers:</b> {names or 'all of them'}.</p>",
            f"<p><b>Time frame:</b> {start or 'first quarter stored'} to {end or 'latest quarter stored'}.</p>",
        ]
        if dynamic:
            title = html.escape(self.help.title("cards", DriverCard.EVOLUTION.value))
            parts.append(f"<p><b>Dynamic:</b> each correlation is also followed quarter by quarter ({title} tab).</p>")
        return parts

    def _fact(self, name: str, value: str) -> str:
        """Write a row of the facts of the definition card.

        Args:
            name (str): The fact.
            value (str): Its value, plain text.

        Returns:
            str: The rich text table row, empty without value.
        """
        if not value:
            return ""
        return (
            f"<tr><td style='color:{self.theme.TEXT_MUTED}; padding:3px 12px 3px 0px' valign='top'>"
            f"{html.escape(name)}</td><td style='padding:3px 0px'>{html.escape(value)}</td></tr>"
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_coverage(self, coverage: Sequence[MetricCoverage]) -> None:
        """Keep what the stored measures cover.

        Args:
            coverage (Sequence[MetricCoverage]): One entry per stored criterion.
        """
        self.coverage = {entry.metric: entry for entry in coverage}
        self.logger.debug("Coverage of %d criteria kept for the tooltips.", len(self.coverage))

    def family(self, family: MetricFamily) -> str:
        """Get the section title of a family of criteria.

        Args:
            family (MetricFamily): The family.

        Returns:
            str: Its title from the `families` help, its value made readable when it has none.
        """
        explained = self.help.family(family)
        return explained.title if explained is not None else family.value.replace("-", " ").capitalize()

    def metric(self, metric: ProviderMetric, role: DriverRole) -> str:
        """Explain a criterion in the role it would play.

        Args:
            metric (ProviderMetric): The criterion.
            role (DriverRole): Target, criterion or control.

        Returns:
            str: The rich text tooltip.
        """
        definition = self.catalog.get(metric)
        if definition is None:
            self.logger.warning("The metric %s has no definition: its tooltip is its key.", metric.value)
            return metric.value
        parts = [
            self._title(definition.label),
            f"<p>{html.escape(definition.description)}</p>",
            f"<p><b>Family:</b> {html.escape(self.family(definition.family))}. "
            f"<b>Unit:</b> {html.escape(definition.unit)}. "
            f"<b>Source:</b> {html.escape(', '.join(definition.sources))}.</p>",
            f"<p><b>Transformed:</b> {html.escape(self._transform(metric))}</p>",
            self._stored(metric),
        ]
        if definition.reading:
            parts.append(f"<p><b>How to read it:</b> {html.escape(definition.reading)}</p>")
        explained = self.help.role(role)
        if explained is not None:
            parts.append(f"<p><b>Role ({html.escape(explained.title)}):</b> {html.escape(explained.summary)}</p>")
        common = self.help.warning(DriverWarningKind.COMMON_CRITERION)
        if definition.family is MetricFamily.SUPPLY_CONTEXT and common is not None:
            parts.append(f"<p><b>{html.escape(common.title)}:</b> {html.escape(common.meaning)}</p>")
        return "<qt>" + "".join(parts) + "</qt>"

    def definition(self, metric: ProviderMetric, role: DriverRole) -> str:
        """Write the definition card of a metric: what it measures, how it is analysed and how to read it.

        Args:
            metric (ProviderMetric): The metric.
            role (DriverRole): The role it would play (target, criterion or control).

        Returns:
            str: The rich text card, for a text browser.
        """
        definition = self.catalog.get(metric)
        if definition is None:
            self.logger.warning("The metric %s has no definition: its card is its key.", metric.value)
            return f"<p>{html.escape(metric.value)}</p>"
        theme = self.theme
        period = self._period(metric)
        stored = self.coverage.get(metric)
        coverage = (
            f"{stored.providers} providers, {stored.first} to {stored.last}, {stored.observations} measures"
            if stored is not None
            else "Nothing stored yet: it is computed at the next run, or after the crawl of its source."
        )
        regression = ""
        if role is DriverRole.TARGET and stored is not None:
            room = stored.providers - 3
            regression = (
                f"On the latest quarter its {stored.providers} providers fit at most {room} criteria (the strongest "
                "are kept). A panel adds the quarters."
                if room >= 1
                else f"Only {stored.providers} providers measure it: no regression on the latest quarter (4 needed), "
                "only the correlations and a panel can answer."
            )
        facts = "".join(
            [
                self._fact("Formula", definition.formula),
                self._fact("Unit", definition.unit),
                self._fact("Analysed as", self._transform(metric)),
                self._fact("Period", f"{self.help.title('periods', period)}. {self.help.text('periods', period)}"),
                self._fact("Sources", ", ".join(definition.sources)),
                self._fact("Stored", coverage),
                self._fact("Regression", regression),
            ]
        )
        explained = self.help.role(role)
        badge = " · can be a target" if definition.target and role is not DriverRole.TARGET else ""
        parts = [
            f"<p style='margin:0; color:{theme.ACCENT}; font-size:11px; font-weight:600'>"
            f"{html.escape((self.family(definition.family) + badge).upper())}</p>",
            f"<p style='margin:2px 0px 8px 0px; font-size:19px; font-weight:700'>{html.escape(definition.label)}</p>",
            f"<p style='margin:0px 0px 10px 0px'>{html.escape(definition.description)}</p>",
            f"<table cellspacing='0' cellpadding='0' style='margin-bottom:12px'>{facts}</table>",
        ]
        if definition.reading:
            parts.append(
                "<table width='100%' cellspacing='0' cellpadding='0' style='margin-bottom:12px'><tr>"
                f"<td width='4' bgcolor='{theme.ACCENT}'></td>"
                f"<td bgcolor='{theme.SURFACE_ALT}' style='padding:10px 12px'>"
                f"<p style='margin:0px 0px 4px 0px; color:{theme.ACCENT}; font-weight:700'>How to read it</p>"
                f"<p style='margin:0'>{html.escape(definition.reading)}</p></td></tr></table>"
            )
        if explained is not None:
            parts.append(
                f"<p style='margin:0; color:{theme.TEXT_MUTED}'><b>As {html.escape(explained.title.lower())}:</b> "
                f"{html.escape(explained.summary)}</p>"
            )
        common = self.help.warning(DriverWarningKind.COMMON_CRITERION)
        if definition.family is MetricFamily.SUPPLY_CONTEXT and common is not None:
            parts.append(
                f"<p style='margin:6px 0px 0px 0px; color:{theme.WARNING}'><b>{html.escape(common.title)}:</b> "
                f"{html.escape(common.meaning)}</p>"
            )
        self.logger.debug("Definition card of %s written for the %s role.", metric.value, role.value)
        return "".join(parts)

    def scope(self, scope: DriverScope) -> str:
        """Explain a scope.

        Args:
            scope (DriverScope): The scope.

        Returns:
            str: The rich text tooltip.
        """
        explained = self.help.choice(scope.value)
        if explained is None:
            self.logger.warning("The scope %s is not explained in the drivers help.", scope.value)
        return "<qt>" + self._title(scope.value) + f"<p>{html.escape(explained.summary if explained else '')}</p></qt>"

    def dynamic(self, scope: DriverScope) -> str:
        """Explain the dynamic mode on a scope.

        Args:
            scope (DriverScope): The scope picked.

        Returns:
            str: The rich text tooltip.
        """
        explained = self.help.choice(f"dynamic-{scope.value}")
        if explained is None:
            self.logger.warning("The dynamic mode on the %s scope is not explained in the drivers help.", scope.value)
        card = DriverCard.EVOLUTION.value
        return (
            "<qt>"
            + self._title(self.help.title("cards", card))
            + f"<p>{html.escape(self.help.text('cards', card))}</p>"
            + f"<p>{html.escape(explained.summary if explained else '')}</p></qt>"
        )

    def role(self, role: DriverRole) -> str:
        """Explain a parameter by its role (the lag, the scope list).

        Args:
            role (DriverRole): The role.

        Returns:
            str: The rich text tooltip.
        """
        explained = self.help.role(role)
        if explained is None:
            self.logger.warning("The role %s is not explained in the drivers help: its tooltip is its key.", role.value)
            return role.value
        return (
            "<qt>"
            + self._title(explained.title)
            + f"<p>{html.escape(explained.summary)}</p><p>{html.escape(explained.details)}</p></qt>"
        )

    def picked(self, role: DriverRole, metrics: List[ProviderMetric]) -> str:
        """Explain a criteria or controls button: its role and what is checked.

        Args:
            role (DriverRole): Criterion or control.
            metrics (List[ProviderMetric]): The checked criteria.

        Returns:
            str: The rich text tooltip.
        """
        explained = self.help.role(role)
        if explained is None:
            self.logger.warning("The %s role is not explained in the drivers help.", role.value)
        self.logger.debug("Tooltip of the %s button: %d picked.", role.value, len(metrics))
        names = ", ".join(html.escape(self.catalog.label(metric)) for metric in metrics) or "none"
        head = self._title(explained.title if explained else role.value)
        body = f"<p>{html.escape(explained.details)}</p>" if explained else ""
        return f"<qt>{head}{body}<p><b>Checked ({len(metrics)}):</b> {names}.</p></qt>"

    def run(
        self,
        target: Optional[ProviderMetric],
        criteria: List[ProviderMetric],
        controls: List[ProviderMetric],
        scope: DriverScope,
        lag: int,
        resamples: int,
        others: int = 0,
        providers: Optional[List[CloudProvider]] = None,
        start: Optional[str] = None,
        end: Optional[str] = None,
        dynamic: bool = False,
    ) -> str:
        """Say exactly what a run will compute with the parameters picked.

        Args:
            target (Optional[ProviderMetric]): The target, `None` without any.
            criteria (List[ProviderMetric]): The criteria.
            controls (List[ProviderMetric]): The controls.
            scope (DriverScope): The scope.
            lag (int): The lag, in quarters (panel only).
            resamples (int): The bootstrap resamples of the intervals.
            others (int): The other targets picked, each analysed by a run of its own.
            providers (Optional[List[CloudProvider]]): The providers picked, `None` for all of them, empty for none.
            start (Optional[str]): The first quarter picked, `None` for the first one stored.
            end (Optional[str]): The last quarter picked, `None` for the latest one stored.
            dynamic (bool): Whether the dynamic mode is on.

        Returns:
            str: The rich text tooltip.
        """
        if target is None or not criteria:
            self.logger.debug("Run tooltip without a target or a criterion: it asks for them.")
            return "<qt>" + self._title("Run") + "<p>Pick a target and at least one criterion.</p></qt>"
        if providers is not None and not providers:
            self.logger.debug("Run tooltip without a provider: it asks for one.")
            return "<qt>" + self._title("Run") + "<p>Pick at least one provider.</p></qt>"
        self.logger.debug(
            "Run tooltip of %s: %d criteria, %d controls, %s scope, %d resamples.",
            target.value,
            len(criteria),
            len(controls),
            scope.value,
            resamples,
        )
        names = ", ".join(html.escape(self.catalog.label(metric)) for metric in criteria)
        held = ", ".join(html.escape(self.catalog.label(metric)) for metric in controls) or "none"
        explained_scope = self.help.choice(scope.value)
        criterion_role = self.help.role(DriverRole.CRITERION)
        parts = [
            self._title("Run"),
            f"<p><b>Explain</b> {html.escape(self.catalog.label(target))} ({html.escape(self._transform(target))})"
            + (f", then {others} more targets, one run each with the same criteria" if others else "")
            + "</p>",
            f"<p><b>With {len(criteria)} criteria:</b> {names}.</p>",
            f"<p><b>Held constant:</b> {held}.</p>",
            f"<p><b>Observations:</b> {html.escape(explained_scope.summary if explained_scope else scope.value)}</p>",
            *self._reach(providers, start, end, dynamic),
        ]
        if scope is DriverScope.PANEL:
            quarters = "quarter" if lag == 1 else "quarters"
            parts.append(f"<p><b>Lag:</b> the criteria {lag} {quarters} before the target.</p>")
        if criterion_role is not None:
            parts.append(f"<p><b>Statistics:</b> {html.escape(criterion_role.details)}</p>")
        parts.append(f"<p><b>Intervals:</b> {resamples} bootstrap resamples, drawn by provider.</p>")
        return "<qt>" + "".join(parts) + "</qt>"
