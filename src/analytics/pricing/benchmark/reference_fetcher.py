from __future__ import annotations

# Standard Library Imports.
import asyncio
import hashlib
import json
import time
from datetime import date
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, Dict, Optional, Sequence, Tuple

# Third Party Imports.
import httpx
from pydantic import JsonValue

# First Party Imports.
from analytics.pricing.exception import BenchmarkSourceError
from crawler.tls.ca_bundle import CaBundle
from models.pricing.benchmark.config.benchmark_config import BenchmarkConfig


class ReferenceFetcher:
    """Download the files and answers of the outside price sources, politely, and keep them for the day.

    Attributes:
        CHUNK (ClassVar[int]): The bytes written at once when a large file is downloaded.
        BUSY (ClassVar[Tuple[int, ...]]): The statuses of a busy source, asked again (`retries`, `retry_s`).
        config (BenchmarkConfig): The wait between requests, the time allowed and the cache folder.
        folder (Path): Where the day's files are kept.
        use_cache (bool): Whether a file kept today is read instead of downloaded again.
        last (float): When the last request was sent (monotonic seconds).
        logger (Logger): The fetcher logger.

    Notes:
        - One request at a time, `delay_ms` apart, with the merged CA bundle of the crawlers (`CaBundle`).
        - The file kept for a request is named by a hash of its URL, parameters and body, the parameters named in
          `hidden` left out (an API key never reaches a file name, nor a log line: only the URL is logged).
        - Large files (the AWS price lists) are streamed to disk, never held in memory.
    """

    CHUNK: ClassVar[int] = 1 << 20
    BUSY: ClassVar[Tuple[int, ...]] = (429, 503)

    def __init__(
        self, config: BenchmarkConfig, root: Path, use_cache: bool = True, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the fetcher.

        Args:
            config (BenchmarkConfig): The benchmark configuration.
            root (Path): The repository, under which the cache folder is.
            use_cache (bool): Whether a file kept today is read instead of downloaded again.
            logger (Optional[Logger]): The fetcher logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.config = config
        self.folder = root / config.cache_dir / date.today().isoformat()
        self.use_cache = use_cache
        self.last = 0.0
        self.logger.debug(
            "Price benchmark fetcher ready: cache %s (%s), %d ms between requests, %d s allowed, %d retries.",
            self.folder,
            "used" if use_cache else "bypassed",
            config.delay_ms,
            config.timeout_s,
            config.retries,
        )
        if not use_cache:
            self.logger.info("The day's cache is bypassed: every source is downloaded again.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _file(self, url: str, parameters: Dict[str, str], body: str, hidden: Sequence[str], suffix: str) -> Path:
        """Name the file kept for a request.

        Args:
            url (str): The URL.
            parameters (Dict[str, str]): Its query parameters.
            body (str): Its body, empty for a GET.
            hidden (Sequence[str]): The parameters left out of the name (API keys).
            suffix (str): The file extension.

        Returns:
            Path: The file in the day's cache folder.
        """
        kept = {name: value for name, value in sorted(parameters.items()) if name not in hidden}
        digest = hashlib.sha256(f"{url}\n{json.dumps(kept)}\n{body}".encode()).hexdigest()[:24]
        if len(kept) != len(parameters):
            self.logger.debug(
                "%d hidden parameters left out of the cache name of %s.", len(parameters) - len(kept), url
            )
        self.logger.debug("Cache file of %s: %s%s.", url, digest, suffix)
        return self.folder / f"{digest}{suffix}"

    def _client(self) -> httpx.AsyncClient:
        """Open an HTTP client.

        Returns:
            httpx.AsyncClient: A client following redirects, with the time allowed and the merged CA bundle.
        """
        self.logger.debug("Opening an HTTP client for the price benchmark.")
        return httpx.AsyncClient(
            timeout=httpx.Timeout(self.config.timeout_s, connect=30),
            follow_redirects=True,
            verify=CaBundle().path(),
            headers={"User-Agent": self.config.user_agent},
        )

    def _cached(self, file: Path) -> Optional[str]:
        """Read a file kept today, when the cache is used.

        Args:
            file (Path): The file.

        Returns:
            Optional[str]: Its text, `None` when it is not kept (or the cache is not used).
        """
        if not self.use_cache:
            self.logger.debug("The cache is bypassed: %s is not read.", file.name)
            return None
        if not file.is_file():
            self.logger.debug("No cached answer %s yet today.", file.name)
            return None
        try:
            body = file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            self.logger.warning("The cached answer %s cannot be read, it is downloaded again: %s", file, e)
            return None
        self.logger.info("Cached answer %s read (%d characters).", file.name, len(body))
        return body

    def _keep(self, file: Path, body: str) -> None:
        """Keep an answer for the day.

        Args:
            file (Path): The file.
            body (str): The answer.
        """
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            file.write_text(body, encoding="utf-8")
        except OSError as e:
            self.logger.warning("The answer cannot be kept in %s: %s", file, e)
            return
        self.logger.debug("Answer kept in %s (%d characters).", file, len(body))

    async def _wait(self) -> None:
        """Wait until the delay since the last request has passed."""
        left = self.last + self.config.delay_ms / 1000 - time.monotonic()
        if left > 0:
            self.logger.debug("Waiting %.1f s before the next request.", left)
            await asyncio.sleep(left)
        else:
            self.logger.debug("No wait needed before the next request.")
        self.last = time.monotonic()

    async def _send(
        self, url: str, parameters: Dict[str, str], headers: Dict[str, str], payload: Optional[str]
    ) -> httpx.Response:
        """Send a request once, after the polite delay.

        Args:
            url (str): The URL.
            parameters (Dict[str, str]): Its query parameters.
            headers (Dict[str, str]): Its headers (never logged).
            payload (Optional[str]): Its JSON body, a GET when `None`.

        Returns:
            httpx.Response: The answer, whatever its status.

        Raises:
            BenchmarkSourceError: If the source does not answer.
        """
        await self._wait()
        self.logger.info("Requesting %s (%s).", url, "GET" if payload is None else "POST")
        self.logger.debug("%d query parameters and %d headers sent to %s.", len(parameters), len(headers), url)
        try:
            async with self._client() as client:
                if payload is None:
                    response = await client.get(url, params=parameters, headers=headers)
                else:
                    sent = {**headers, "Content-Type": "application/json"}
                    response = await client.post(url, params=parameters, headers=sent, content=payload)
        except httpx.HTTPError as e:
            self.logger.error("%s cannot be read: %s", url, type(e).__name__)
            raise BenchmarkSourceError(url, f"no answer ({type(e).__name__})") from e
        self.logger.debug("%s answered HTTP %d (%d bytes).", url, response.status_code, len(response.content))
        return response

    def _pause(self, response: httpx.Response, attempt: int) -> float:
        """Tell how long to wait before asking a busy source again.

        Args:
            response (httpx.Response): The busy answer.
            attempt (int): The attempts made so far, from 0.

        Returns:
            float: The seconds the source asks in `Retry-After`, else `retry_s` doubled at each attempt.
        """
        asked = response.headers.get("Retry-After", "")
        if asked.isdigit():
            self.logger.debug("The source asks to wait %s s.", asked)
            return float(asked)
        return float(self.config.retry_s * 2**attempt)

    async def _request(
        self, url: str, parameters: Dict[str, str], headers: Dict[str, str], payload: Optional[str]
    ) -> str:
        """Send a request and read its answer, asking a busy source again.

        Args:
            url (str): The URL.
            parameters (Dict[str, str]): Its query parameters.
            headers (Dict[str, str]): Its headers (never logged).
            payload (Optional[str]): Its JSON body, a GET when `None`.

        Returns:
            str: The answer.

        Raises:
            BenchmarkSourceError: If the source does not answer, answers with an error, or is still busy after
                `retries` attempts.
        """
        attempt = 0
        response = await self._send(url, parameters, headers, payload)
        while response.status_code in self.BUSY and attempt < self.config.retries:
            pause = self._pause(response, attempt)
            attempt += 1
            self.logger.warning(
                "%s answered HTTP %d: asked again in %.0f s (attempt %d of %d).",
                url,
                response.status_code,
                pause,
                attempt,
                self.config.retries,
            )
            await asyncio.sleep(pause)
            response = await self._send(url, parameters, headers, payload)
        if response.status_code >= 400:
            self.logger.error("%s answered HTTP %d after %d attempts.", url, response.status_code, attempt + 1)
            raise BenchmarkSourceError(url, f"HTTP {response.status_code}")
        if attempt:
            self.logger.info("%s answered after %d busy answers.", url, attempt)
        return response.text

    ############################
    # Publicly Exposed Methods #
    ############################

    async def text(
        self,
        url: str,
        parameters: Optional[Dict[str, str]] = None,
        headers: Optional[Dict[str, str]] = None,
        hidden: Sequence[str] = (),
        payload: Optional[str] = None,
    ) -> str:
        """Read a small answer, from the day's cache when it is kept.

        Args:
            url (str): The URL.
            parameters (Optional[Dict[str, str]]): Its query parameters.
            headers (Optional[Dict[str, str]]): Its headers (never logged nor kept).
            hidden (Sequence[str]): The parameters left out of the cache name (API keys).
            payload (Optional[str]): Its JSON body, a GET when `None`.

        Returns:
            str: The answer.

        Raises:
            BenchmarkSourceError: If the source does not answer, or answers with an error.
        """
        query = parameters or {}
        file = self._file(url, query, payload or "", hidden, ".txt")
        self.logger.debug("Reading %s (%d parameters, %s).", url, len(query), "POST" if payload else "GET")
        cached = self._cached(file)
        if cached is not None:
            return cached
        body = await self._request(url, query, headers or {}, payload)
        if not body.strip():
            self.logger.warning("%s answered with an empty body.", url)
        self.logger.info("%s read (%d characters).", url, len(body))
        self._keep(file, body)
        return body

    async def json(
        self,
        url: str,
        parameters: Optional[Dict[str, str]] = None,
        headers: Optional[Dict[str, str]] = None,
        hidden: Sequence[str] = (),
        payload: Optional[str] = None,
    ) -> JsonValue:
        """Read a JSON answer, from the day's cache when it is kept.

        Args:
            url (str): The URL.
            parameters (Optional[Dict[str, str]]): Its query parameters.
            headers (Optional[Dict[str, str]]): Its headers (never logged nor kept).
            hidden (Sequence[str]): The parameters left out of the cache name (API keys).
            payload (Optional[str]): Its JSON body, a GET when `None`.

        Returns:
            JsonValue: The decoded answer.

        Raises:
            BenchmarkSourceError: If the source does not answer, answers with an error or not with JSON.
        """
        body = await self.text(url, parameters, headers, hidden, payload)
        try:
            document: JsonValue = json.loads(body)
            self.logger.debug(
                "%s decoded as a JSON %s of %d entries.",
                url,
                type(document).__name__,
                len(document) if isinstance(document, (list, dict)) else 1,
            )
        except json.JSONDecodeError as e:
            self.logger.error("%s did not answer with JSON: %s", url, e.msg)
            raise BenchmarkSourceError(url, f"the answer is not JSON ({e.msg})") from e
        return document

    async def download(self, url: str) -> Path:
        """Download a large file to the day's cache, streamed, unless it is kept already.

        Args:
            url (str): The file.

        Returns:
            Path: The downloaded file.

        Raises:
            BenchmarkSourceError: If it cannot be downloaded or written.
        """
        file = self._file(url, {}, "", (), Path(url).suffix or ".bin")
        if self.use_cache and file.is_file():
            self.logger.info("Reading the cached file %s of %s (%d MB).", file.name, url, file.stat().st_size >> 20)
            return file
        if not self.use_cache:
            self.logger.debug("The cache is bypassed: %s is downloaded again.", url)
        await self._wait()
        partial = file.with_suffix(file.suffix + ".part")
        self.logger.info("Downloading %s.", url)
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            async with self._client() as client, client.stream("GET", url) as response:
                if response.status_code >= 400:
                    self.logger.error("%s answered HTTP %d.", url, response.status_code)
                    raise BenchmarkSourceError(url, f"HTTP {response.status_code}")
                self.logger.debug("%s answered HTTP %d: streaming it to %s.", url, response.status_code, partial)
                written = 0
                with partial.open("wb") as out:
                    async for chunk in response.aiter_bytes(self.CHUNK):
                        out.write(chunk)
                        written += len(chunk)
                        if written % (self.CHUNK * 50) < len(chunk):
                            self.logger.debug("%d MB of %s downloaded so far.", written >> 20, url)
            partial.replace(file)
        except httpx.HTTPError as e:
            self.logger.error("%s cannot be downloaded: %s", url, type(e).__name__)
            raise BenchmarkSourceError(url, f"no answer ({type(e).__name__})") from e
        except OSError as e:
            self.logger.error("%s cannot be written to %s: %s", url, file, e)
            raise BenchmarkSourceError(url, f"the file cannot be written ({e})") from e
        self.logger.info("%s downloaded (%d MB).", url, file.stat().st_size >> 20)
        return file
