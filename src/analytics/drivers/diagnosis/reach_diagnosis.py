from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, Iterable, List, Optional

# First Party Imports.
from analytics.drivers.matrix.driver_panel import DriverPanel
from models.cloud.enums import CloudProvider
from models.drivers.metrics.provider_metric_value import ProviderMetricValue
from models.drivers.query.driver_query import DriverQuery


class ReachDiagnosis:
    """Say why the providers and the time frame of an analysis leave its target without any value.

    Attributes:
        SHOWN_PROVIDERS (ClassVar[int]): The providers named in a sentence, the others counted.
        panel (DriverPanel): Gives the names of the metrics and the bounds of a time frame.
        provider_names (Dict[CloudProvider, str]): The display name of each provider, its key by default.
        logger (Logger): The diagnosis logger.

    Notes:
        A sentence names the one thing to change: the source to crawl, the providers to pick, or the frame to widen.
    """

    SHOWN_PROVIDERS: ClassVar[int] = 5

    def __init__(
        self,
        panel: DriverPanel,
        provider_names: Optional[Dict[CloudProvider, str]] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the diagnosis.

        Args:
            panel (DriverPanel): Gives the names of the metrics and the bounds of a time frame.
            provider_names (Optional[Dict[CloudProvider, str]]): The display name of each provider, its key by default.
            logger (Optional[Logger]): The diagnosis logger.
        """
        self.panel = panel
        self.provider_names = provider_names if provider_names else {}
        self.logger = logger if logger else getLogger(__name__)
        self.logger.debug("Reach diagnosis ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _name(self, provider: CloudProvider) -> str:
        """Get the name of a provider.

        Args:
            provider (CloudProvider): The provider.

        Returns:
            str: Its display name, its key when it has none.
        """
        return self.provider_names.get(provider, provider.value)

    def _names(self, providers: Iterable[CloudProvider]) -> str:
        """Name providers in a sentence.

        Args:
            providers (Iterable[CloudProvider]): The providers.

        Returns:
            str: Their names, sorted, the ones past `SHOWN_PROVIDERS` counted.
        """
        names = sorted(self._name(provider) for provider in set(providers))
        shown = ", ".join(names[: self.SHOWN_PROVIDERS])
        others = len(names) - self.SHOWN_PROVIDERS
        self.logger.debug("%d providers named in a sentence.", len(names))
        return f"{shown} and {others} more" if others > 0 else shown

    ############################
    # Publicly Exposed Methods #
    ############################

    def target_gap(self, query: DriverQuery, values: List[ProviderMetricValue]) -> Optional[str]:
        """Say why an analysis reads no value of its target.

        Args:
            query (DriverQuery): The analysis.
            values (List[ProviderMetricValue]): The stored measures, of every provider and quarter.

        Returns:
            Optional[str]: What to change, `None` when the target has a value for the providers and the frame picked.
        """
        label = self.panel.catalog.label(query.target)
        stored = [value for value in values if value.metric is query.target]
        if not stored:
            self.logger.warning("Nothing is stored for %s.", query.target)
            return (
                f"Nothing is stored for {label} yet: crawl its source, or type its values in "
                "conf/metrics/manual-metrics.yaml."
            )
        picked = [value for value in stored if not query.providers or value.provider in query.providers]
        if not picked:
            self.logger.warning("None of the %d providers picked measures %s.", len(query.providers), query.target)
            who = (
                f"{self._name(query.providers[0])} does not measure {label}"
                if len(query.providers) == 1
                else f"None of the {len(query.providers)} providers picked measures {label}"
            )
            return f"{who}: pick {self._names(value.provider for value in stored)}."
        if any(self.panel.inside(value.period, query) for value in picked):
            self.logger.debug("%s has values for the providers and the frame picked.", query.target)
            return None
        calendar = self.panel.calendar
        first = min((value.period for value in picked), key=calendar.index)
        last = max((value.period for value in picked), key=calendar.index)
        self.logger.warning("%s has no value between %s and %s.", query.target, query.start, query.end)
        whose = " for the providers picked" if query.providers else ""
        return (
            f"{label} is measured from {first} to {last}{whose}, outside the time frame "
            f"{query.start or 'first'} to {query.end or 'latest'}: widen the time frame."
        )
