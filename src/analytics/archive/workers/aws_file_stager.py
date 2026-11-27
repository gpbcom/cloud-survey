from __future__ import annotations

# Standard Library Imports.
import asyncio
import logging
import uuid
from logging import Logger, getLogger
from logging.handlers import RotatingFileHandler
from typing import Dict, List, Optional

# First Party Imports.
from crawler.archive.aws_prices.crawler import AwsArchivePriceCrawler
from crawler.exception import CrawlerError
from logger import setup_logging
from models.archive.workers.aws_file_job import AwsFileJob
from models.archive.workers.aws_file_share import AwsFileShare
from models.cloud.enums import CloudProvider
from models.cloud.prices.facts.service_price import ServicePrice
from storage.exception import StorageError
from storage.storage import Storage


class AwsFileStager:
    """Read a share of the region files of an AWS version and stage their prices, each file under a run of its own.

    Attributes:
        job (AwsFileJob): The share read.
        logger (Logger): The stager logger.

    Notes:
        - It runs in a worker process (`stage_share`), with a storage of its own, so that several shares of a
          version are read and parsed on several processor cores at once: a version of EC2 holds millions of
          prices, and turning each row into a price is the slow part, not the download.
        - It only stages: the backfill merges each run into the history afterwards, one at a time.
        - A storage or crawler failure is returned (`error`), not raised: an exception may not cross the process
          boundary whole.
    """

    def __init__(self, job: AwsFileJob, logger: Optional[Logger] = None) -> None:
        """Initialize the stager.

        Args:
            job (AwsFileJob): The share read.
            logger (Optional[Logger]): The stager logger.
        """
        self.job = job
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    async def _stage(self, storage: Storage) -> AwsFileShare:
        """Read the share and stage its prices.

        Args:
            storage (Storage): The open storage.

        Returns:
            AwsFileShare: The runs staged and the files read, or why the share stopped.
        """
        job = self.job
        crawler = AwsArchivePriceCrawler(
            job.offer,
            job.version,
            job.regions,
            dict(job.done),
            files_at_once=job.files_at_once,
            share=job.share,
            shares=job.shares,
        )
        crawler.use_prices(CloudProvider.AWS, {}, job.delay_s)
        runs: Dict[str, str] = {}
        batches: Dict[str, List[ServicePrice]] = {}
        staged = 0
        try:
            async for item in crawler.stream():
                fact = item.get(crawler.PRICE_MODEL_KEY)
                if not isinstance(fact, ServicePrice):
                    continue
                runs.setdefault(fact.source_url, f"backfill-{uuid.uuid4().hex[:12]}")
                batches.setdefault(fact.source_url, []).append(fact)
                if len(batches[fact.source_url]) >= job.batch:
                    staged += await storage.prices.stage(runs[fact.source_url], batches.pop(fact.source_url))
            for source, batch in batches.items():
                staged += await storage.prices.stage(runs[source], batch)
        except (StorageError, CrawlerError) as e:
            self.logger.error("Share %d of AWS %s %s stopped: %s", job.share, job.offer, job.version.begins, e)
            return AwsFileShare(runs=runs, staged=staged, failures=sorted(crawler.price_failures), error=str(e))
        self.logger.info(
            "Share %d/%d of AWS %s %s staged: %d prices over %d files.",
            job.share + 1,
            job.shares,
            job.offer,
            job.version.begins,
            staged,
            len(runs),
        )
        return AwsFileShare(
            runs=runs,
            staged=staged,
            reads=list(crawler.price_reads.values()),
            failures=sorted(crawler.price_failures),
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(self, storage: Optional[Storage] = None) -> AwsFileShare:
        """Read the share and stage its prices.

        Args:
            storage (Optional[Storage]): An open storage to stage into, `None` to open one from the job's settings
                (in a worker process).

        Returns:
            AwsFileShare: The runs staged and the files read, or why the share stopped.
        """
        if storage is not None:
            return await self._stage(storage)
        try:
            async with Storage(self.job.storage, self.logger) as opened:
                return await self._stage(opened)
        except StorageError as e:
            self.logger.error(
                "The storage of share %d of AWS %s cannot be opened: %s", self.job.share, self.job.offer, e
            )
            return AwsFileShare(error=str(e))


def init_worker() -> None:
    """Set the logging of a worker process: the application's, without its log file (one process rotates it)."""
    setup_logging()
    loggers = [logging.getLogger(), *logging.Logger.manager.loggerDict.values()]
    for found in loggers:
        if not isinstance(found, logging.Logger):
            continue
        for handler in list(found.handlers):
            if isinstance(handler, RotatingFileHandler):
                found.removeHandler(handler)
                handler.close()
    getLogger(__name__).debug("AWS file worker ready: logging to the console only.")


def stage_share(job: AwsFileJob) -> AwsFileShare:
    """Read and stage a share of an AWS version in a worker process (the entry point of the process pool).

    Args:
        job (AwsFileJob): The share read.

    Returns:
        AwsFileShare: The runs staged and the files read, or why the share stopped.
    """
    return asyncio.run(AwsFileStager(job).run())
