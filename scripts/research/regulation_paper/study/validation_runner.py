from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import AsyncIterator, Callable, ClassVar, Dict, List, Optional, Sequence, Set

# First Party Imports.
from scripts.research.regulation_paper.checks.catalogue.breadth import BreadthCheck
from scripts.research.regulation_paper.checks.catalogue.innovation import InnovationCheck
from scripts.research.regulation_paper.checks.claim import ClaimCheck
from scripts.research.regulation_paper.checks.costs.egress_share import EgressShareCheck
from scripts.research.regulation_paper.checks.costs.switching_savings import SwitchingSavingsCheck
from scripts.research.regulation_paper.checks.costs.use_case_coster import UseCaseCoster
from scripts.research.regulation_paper.checks.market.concentration import ConcentrationCheck
from scripts.research.regulation_paper.checks.market.growth import GrowthCheck
from scripts.research.regulation_paper.checks.market.share_trend import ShareTrendCheck
from scripts.research.regulation_paper.checks.prices.egress_price import EgressPriceCheck
from scripts.research.regulation_paper.checks.prices.storage_shift import StorageShiftCheck
from scripts.research.regulation_paper.checks.pricing.offer_prices import OfferPrices
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.db.database_error import DatabaseError
from scripts.research.regulation_paper.db.readers.item_price_reader import ItemPriceReader
from scripts.research.regulation_paper.db.readers.price_reader import PriceReader
from scripts.research.regulation_paper.db.readers.profile_reader import ProfileReader
from scripts.research.regulation_paper.models.enums import CheckKind, Verdict
from scripts.research.regulation_paper.models.offers.offer_catalog import OfferCatalog
from scripts.research.regulation_paper.models.paper.claim_spec import ClaimSpec
from scripts.research.regulation_paper.models.paper.spec import PaperSpec
from scripts.research.regulation_paper.models.providers.provider_directory import ProviderDirectory
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult


class ValidationRunner:
    """Test every claim of the paper on the cloud-survey database.

    Attributes:
        SLOW (ClassVar[Set[CheckKind]]): The checks that price every use case, run last.
        paper (PaperSpec): The paper and its claims.
        offers (OfferCatalog): The egress and storage offers read at each provider.
        providers (ProviderDirectory): The display name and colour of each provider.
        url (str): The database address.
        logger (Logger): The runner logger.

    Notes:
        A claim without check gets its "not testable" result at once. A check that fails (a query fails, a
        parameter is missing) gives a "not testable" result saying why, and the error is logged: one failure never
        stops the other checks.
    """

    SLOW: ClassVar[Set[CheckKind]] = {CheckKind.EGRESS_SHARE, CheckKind.SWITCHING_SAVINGS}

    def __init__(
        self,
        paper: PaperSpec,
        offers: OfferCatalog,
        providers: ProviderDirectory,
        url: str,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the runner.

        Args:
            paper (PaperSpec): The paper and its claims.
            offers (OfferCatalog): The egress and storage offers read at each provider.
            providers (ProviderDirectory): The display name and colour of each provider.
            url (str): The database address.
            logger (Optional[Logger]): The runner logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.paper = paper
        self.offers = offers
        self.providers = providers
        self.url = url

    ############################
    # Internal Helpers Methods #
    ############################

    def _checks(self, database: Database, progress: Callable[[str], None]) -> Dict[CheckKind, ClaimCheck]:
        """Build the checks, sharing the providers' prices and the use cases' costs.

        Args:
            database (Database): The open database.
            progress (Callable[[str], None]): Receives the progress lines.

        Returns:
            Dict[CheckKind, ClaimCheck]: The check of each kind.
        """
        self.logger.debug("Build the checks, sharing the providers' prices and the use cases' costs.")
        db, paper, names, logger = database, self.paper, self.providers, self.logger
        prices = OfferPrices(PriceReader(database, logger), self.offers, logger)
        coster = UseCaseCoster(
            prices, ItemPriceReader(database, logger), ProfileReader(database, logger), progress, logger
        )
        return {
            CheckKind.CONCENTRATION: ConcentrationCheck(db, paper, names, logger),
            CheckKind.SHARE_TREND: ShareTrendCheck(db, paper, names, logger),
            CheckKind.GROWTH: GrowthCheck(db, paper, names, logger),
            CheckKind.BREADTH: BreadthCheck(db, paper, names, logger),
            CheckKind.INNOVATION: InnovationCheck(db, paper, names, logger),
            CheckKind.EGRESS_PRICE: EgressPriceCheck(db, paper, names, prices, logger),
            CheckKind.STORAGE_SHIFT: StorageShiftCheck(db, paper, names, prices, logger),
            CheckKind.EGRESS_SHARE: EgressShareCheck(db, paper, names, coster, prices, logger),
            CheckKind.SWITCHING_SAVINGS: SwitchingSavingsCheck(db, paper, names, coster, prices, logger),
        }

    def _order(self) -> List[ClaimSpec]:
        """Order the claims to run: the use-case costing last, so the quick results come first.

        Returns:
            List[ClaimSpec]: The claims, in the order they run.
        """
        self.logger.debug("Order the claims to run: the use-case costing last, so the quick results come first.")
        return sorted(self.paper.claims, key=lambda claim: claim.check in self.SLOW)

    ############################
    # Publicly Exposed Methods #
    ############################

    def placeholder(
        self, claim: ClaimSpec, verdict: Verdict, observed: str, finding: str, caveats: Sequence[str] = ()
    ) -> ClaimResult:
        """Write the result of a claim no check measured: not testable, or still pending.

        Args:
            claim (ClaimSpec): The claim.
            verdict (Verdict): `NOT_TESTABLE` or `PENDING`.
            observed (str): What the data gives.
            finding (str): Why it has no measured result.
            caveats (Sequence[str]): What else to know.

        Returns:
            ClaimResult: Its result, with the missing data and where to find it.
        """
        self.logger.info(
            "Write the result of a claim no check measured: not testable, or still pending (verdict=%s, observed=%s, "
            "finding=%s, caveats=%d).",
            verdict,
            observed,
            finding,
            len(caveats),
        )
        return ClaimResult(
            key=claim.key,
            title=claim.title,
            statement=claim.statement,
            paper_value=claim.paper_value,
            paper_source=claim.paper_source,
            verdict=verdict,
            observed=observed,
            finding=finding,
            caveats=list(caveats),
            missing=claim.missing,
            where=list(claim.where),
        )

    async def run(self, progress: Callable[[str], None]) -> AsyncIterator[ClaimResult]:
        """Test every claim, yielding each result as soon as it is known.

        Args:
            progress (Callable[[str], None]): Receives the progress lines.

        Yields:
            ClaimResult: The result of each claim, the quick ones first.

        Raises:
            DatabaseError: If the database cannot be reached.
        """
        self.logger.info("Test every claim, yielding each result as soon as it is known.")
        claims = self._order()
        async with Database(self.url, self.logger) as database:
            checks = self._checks(database, progress)
            for position, claim in enumerate(claims, start=1):
                progress(f"Checking {position}/{len(claims)}: {claim.title}")
                check = checks.get(claim.check) if claim.check is not None else None
                if check is None:
                    needed = f"The project holds no data to test it. Needed: {claim.missing}"
                    yield self.placeholder(claim, Verdict.NOT_TESTABLE, "No data in the project", needed)
                    continue
                try:
                    yield await check.run(claim)
                except (DatabaseError, KeyError) as e:
                    self.logger.error("The check of %r failed: %s", claim.key, e)
                    yield self.placeholder(
                        claim,
                        Verdict.NOT_TESTABLE,
                        "The check failed.",
                        f"The check could not run: {e}",
                        ["Fix the error and run again."],
                    )
