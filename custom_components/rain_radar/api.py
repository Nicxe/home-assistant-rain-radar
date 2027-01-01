"""Async HTTP client helpers for Rain Radar providers."""

from __future__ import annotations

import asyncio
from collections import Counter, OrderedDict
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from copy import copy
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from io import BytesIO
import json
import logging
import math
import random
from typing import Any

from aiohttp import ClientError, ClientResponse, ClientSession
from homeassistant.core import HomeAssistant
from homeassistant.helpers import aiohttp_client
from PIL import Image

from .const import (
    MET_NO_LOCATIONFORECAST_COMPLETE_URL,
    MET_NO_NOWCAST_COMPLETE_URL,
    get_user_agent,
)
from .providers.models import CacheMetadata

_LOGGER = logging.getLogger(__name__)
_MAX_CACHE_ENTRIES = 256
_MAX_CACHE_BYTES = 32 * 1024 * 1024
_MAX_JSON_BYTES = 2 * 1024 * 1024
_MAX_ERROR_BYTES = 8192
# The largest regional mosaic is 2392 x 2265 (20.7 MiB as 8-bit RGBA).
_MAX_IMAGE_BYTES = 24 * 1024 * 1024
_MAX_IMAGE_PIXELS = 4096 * 4096
_IMAGE_SLOTS = "rain_radar_image_slots"
_MAX_IMAGE_REQUESTS = 3


class RainRadarApiError(Exception):
    """Base API error."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        reason: str | None = None,
    ) -> None:
        """Initialize an error with safe, structured request diagnostics."""
        super().__init__(message)
        self.status_code = status_code
        self.reason = reason
        self.next_retry: datetime | None = None
        self.last_attempt: datetime | None = None


class RainRadarApiAuthError(RainRadarApiError):
    """Authentication or User-Agent/contact error."""


class RainRadarApiTemporaryError(RainRadarApiError):
    """Temporary provider or connection error."""

    def __init__(
        self,
        message: str,
        *,
        retry_after: float | None = None,
        status_code: int | None = None,
        reason: str | None = None,
    ) -> None:
        """Initialize a temporary error with the provider's retry delay."""
        super().__init__(message, status_code=status_code, reason=reason)
        self.retry_after = retry_after


class RainRadarApiRateLimitedError(RainRadarApiTemporaryError):
    """Provider rate limit error."""


@dataclass(slots=True)
class _CachedResponse:
    """Cached response and HTTP cache validators."""

    payload: dict[str, Any] | list[Any] | bytes
    metadata: CacheMetadata
    size: int
    content_type: str | None = None


class RainRadarApiClient:
    """Small async JSON client with conditional request support."""

    def __init__(self, hass: HomeAssistant, contact: str) -> None:
        """Initialize the API client."""
        self.hass = hass
        self._contact = contact.strip()
        self._cache: OrderedDict[str, _CachedResponse] = OrderedDict()
        self._inflight: dict[str, asyncio.Task] = {}
        self._failures: OrderedDict[str, tuple[datetime, RainRadarApiError, int]] = (
            OrderedDict()
        )
        self._not_before: dict[str, datetime] = {}
        self.last_attempt: datetime | None = None
        self.last_success: datetime | None = None
        self.last_response_bytes: int | None = None
        self._started_at = datetime.now(UTC)
        self._http_status: Counter[str] = Counter()
        self._requests_started = 0
        self._completed_body_bytes = 0
        self._failed_fetches = 0
        self._cache_hits = 0
        self._shared_waits = 0
        self._backoff_hits = 0
        self._scheduled_hits = 0
        self._retries = 0

    @property
    def response_stats(self) -> dict[str, Any]:
        """Expose counts without request identifiers, coordinates or URLs."""
        return {
            "since": self._started_at.isoformat(),
            "requests_started": self._requests_started,
            "http_status": dict(self._http_status),
            "completed_body_bytes": self._completed_body_bytes,
            "failed_fetches": self._failed_fetches,
            "cache_hits": self._cache_hits,
            "shared_waits": self._shared_waits,
            "backoff_hits": self._backoff_hits,
            "scheduled_hits": self._scheduled_hits,
            "retries": self._retries,
            "last_body_bytes": self.last_response_bytes,
            "cached_body_bytes": sum(item.size for item in self._cache.values()),
            "cached_responses": len(self._cache),
            "in_flight": len(self._inflight),
        }

    @property
    def contact(self) -> str:
        """Return configured provider contact."""
        return self._contact

    def set_contact(self, contact: str) -> None:
        """Update configured provider contact."""
        self._contact = contact.strip()

    def _headers(
        self,
        cache_key: str | None = None,
        *,
        accept: str = "application/json",
    ) -> dict[str, str]:
        headers = {
            "Accept": accept,
            "User-Agent": get_user_agent(self.hass),
        }
        if cache_key and (cached := self._cache.get(cache_key)):
            if cached.metadata.etag:
                headers["If-None-Match"] = cached.metadata.etag
            if cached.metadata.last_modified:
                headers["If-Modified-Since"] = cached.metadata.last_modified
        return headers

    async def _async_request(
        self,
        cache_key: str,
        fetch: Callable[[], Coroutine],
        *,
        minimum_interval: int = 0,
    ) -> tuple:
        """Reuse fresh data, one in-flight request, and bounded failure backoff."""
        now = datetime.now(UTC)
        cached = self._cache.get(cache_key)
        if cached and cached.metadata.expires_at and cached.metadata.expires_at > now:
            self._cache_hits += 1
            self._cache.move_to_end(cache_key)
            metadata = replace(cached.metadata, from_cache=True)
            if isinstance(cached.payload, bytes):
                return (
                    cached.payload,
                    metadata,
                    cached.content_type or "application/octet-stream",
                )
            return cached.payload, metadata
        if (task := self._inflight.get(cache_key)) and not task.done():
            self._shared_waits += 1
            return await asyncio.shield(task)
        failure = self._failures.get(cache_key)
        if failure and failure[0] > now:
            self._backoff_hits += 1
            raise copy(failure[1])
        if (not_before := self._not_before.get(cache_key)) and not_before > now:
            self._scheduled_hits += 1
            if cached and not cached.metadata.no_cache:
                return cached.payload, replace(cached.metadata, from_cache=True)
            error = RainRadarApiTemporaryError(
                "Waiting for the permitted provider request time",
                reason="scheduled_refresh",
            )
            error.next_retry = not_before
            raise error

        async def run() -> tuple:
            if failure:
                self._retries += 1
            self.last_attempt = datetime.now(UTC)
            if minimum_interval:
                self._not_before = {
                    key: value
                    for key, value in self._not_before.items()
                    if value > self.last_attempt
                }
                self._not_before[cache_key] = self.last_attempt + timedelta(
                    seconds=minimum_interval + random.uniform(1, 60)
                )
            try:
                result = await fetch()
            except RainRadarApiError as err:
                self._failed_fetches += 1
                err.last_attempt = self.last_attempt
                count = failure[2] + 1 if failure else 1
                delay = min(900, 30 * 2 ** min(count - 1, 5)) * random.uniform(1, 1.2)
                delay = max(delay, getattr(err, "retry_after", None) or 0)
                err.next_retry = max(
                    datetime.now(UTC) + timedelta(seconds=delay),
                    self._not_before.get(cache_key, datetime.now(UTC)),
                )
                if minimum_interval:
                    self._not_before[cache_key] = err.next_retry
                # Tracebacks retain response buffers. Store only a clean exception
                # and raise fresh copies while the request is backing off.
                self._failures[cache_key] = (err.next_retry, copy(err), count)
                self._failures.move_to_end(cache_key)
                while len(self._failures) > _MAX_CACHE_ENTRIES:
                    self._failures.popitem(last=False)
                raise
            else:
                self._failures.pop(cache_key, None)
                self.last_success = datetime.now(UTC)
                if minimum_interval and result[1].expires_at:
                    self._not_before[cache_key] = max(
                        self._not_before[cache_key], result[1].expires_at
                    )
                return result
            finally:
                self._inflight.pop(cache_key, None)

        task = self.hass.async_create_background_task(
            run(), "Rain Radar HTTP request", eager_start=False
        )
        self._inflight[cache_key] = task
        return await asyncio.shield(task)

    async def async_get_json(self, cache_key: str, url: str, **kwargs) -> tuple:
        """Fetch JSON respecting freshness, concurrent consumers, and retry delays."""
        minimum_interval = kwargs.pop("minimum_interval", 0)
        client = self
        if minimum_interval:
            # Product caches and request gates survive entry reloads and cannot
            # be evicted by radar images. The normalized request identifies a point.
            shared = self.hass.data.setdefault("rain_radar_scheduled_json", {})
            if url not in shared:
                shared[url] = self.__class__(self.hass, "")
            client = shared[url]
            cache_key = json.dumps([url, kwargs.get("params")], sort_keys=True)
        return await client._async_request(
            cache_key,
            lambda: client._async_fetch_json(cache_key, url, **kwargs),
            minimum_interval=minimum_interval,
        )

    async def async_get_bytes(self, cache_key: str, url: str, **kwargs) -> tuple:
        """Fetch an image once while its HTTP cache remains fresh."""
        return await self._async_request(
            cache_key, lambda: self._async_fetch_bytes(cache_key, url, **kwargs)
        )

    @asynccontextmanager
    async def _request(
        self,
        session: ClientSession,
        url: str,
        params: dict[str, Any] | None,
        headers: dict[str, str],
    ) -> AsyncIterator[ClientResponse]:
        """Count HTTP attempts after admission, without saving request details."""
        self._requests_started += 1
        async with session.get(
            url, params=params, headers=headers, allow_redirects=False
        ) as response:
            self._http_status[str(response.status)] += 1
            yield response

    async def _async_fetch_json(
        self,
        cache_key: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        request_timeout: int = 15,
        auth_required: bool = False,
        default_cache_ttl: int = 0,
    ) -> tuple[dict[str, Any] | list[Any], CacheMetadata]:
        """Fetch JSON and reuse cached payload on 304 responses."""
        session = aiohttp_client.async_get_clientsession(self.hass)
        cached = self._cache.get(cache_key)
        headers = self._headers(cache_key)

        try:
            async with asyncio.timeout(request_timeout):
                async with self._request(session, url, params, headers) as response:
                    if response.status == 304:
                        if cached is None:
                            raise RainRadarApiError(
                                "Provider returned 304 without cached data",
                                status_code=304,
                                reason="invalid_response",
                            )
                        if not isinstance(cached.payload, (dict, list)):
                            raise RainRadarApiError(
                                "Provider returned cached non-JSON data",
                                status_code=304,
                                reason="invalid_response",
                            )
                        metadata = _validated_cache_metadata(response, cached.metadata)
                        self._store_cache(cache_key, replace(cached, metadata=metadata))
                        return cached.payload, metadata

                    await self._raise_for_status(
                        response, url, auth_required=auth_required
                    )
                    content_type = _media_type(response)
                    if content_type != "application/json" and not (
                        content_type.startswith("application/")
                        and content_type.endswith("+json")
                    ):
                        raise _invalid_response(response)
                    raw = await _read_limited(response, _MAX_JSON_BYTES)
                    self.last_response_bytes = len(raw)
                    self._completed_body_bytes += self.last_response_bytes
                    try:
                        payload = (
                            await self.hass.async_add_executor_job(json.loads, raw)
                            if len(raw) > 128 * 1024
                            else json.loads(raw)
                        )
                    except (ValueError, RecursionError):
                        raise _invalid_response(response) from None
                    if not isinstance(payload, (dict, list)):
                        raise _invalid_response(response)
                    metadata = _cache_metadata_from_response(response)
                    if metadata.expires_at is None and default_cache_ttl:
                        metadata = replace(
                            metadata,
                            expires_at=metadata.fetched_at
                            + timedelta(seconds=default_cache_ttl),
                        )
        except TimeoutError:
            raise RainRadarApiTemporaryError(
                "Timed out fetching provider data", reason="timeout"
            ) from None
        except ClientError:
            raise RainRadarApiTemporaryError(
                "Error fetching provider data", reason="network"
            ) from None

        self._store_cache(cache_key, _CachedResponse(payload, metadata, len(raw)))
        return payload, metadata

    async def _async_fetch_bytes(
        self,
        cache_key: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        request_timeout: int = 15,
        accept: str = "image/png",
        immutable: bool = False,
    ) -> tuple[bytes, CacheMetadata, str]:
        """Fetch bytes and reuse cached payload on 304 responses."""
        session = aiohttp_client.async_get_clientsession(self.hass)
        cached = self._cache.get(cache_key)
        headers = self._headers(cache_key, accept=accept)

        slots = self.hass.data.get(_IMAGE_SLOTS)
        if slots is None:
            slots = self.hass.data[_IMAGE_SLOTS] = asyncio.Semaphore(
                _MAX_IMAGE_REQUESTS
            )
        try:
            # Include queue time. In-flight duplicates already share a single task.
            async with (
                asyncio.timeout(request_timeout),
                slots,
                self._request(session, url, params, headers) as response,
            ):
                if response.status == 304:
                    if cached is None:
                        raise RainRadarApiError(
                            "Provider returned 304 without cached data",
                            status_code=304,
                            reason="invalid_response",
                        )
                    if not isinstance(cached.payload, bytes):
                        raise RainRadarApiError(
                            "Provider returned cached non-binary data",
                            status_code=304,
                            reason="invalid_response",
                        )
                    metadata = _validated_cache_metadata(response, cached.metadata)
                    self._store_cache(
                        cache_key,
                        replace(cached, metadata=metadata),
                    )
                    return (
                        cached.payload,
                        metadata,
                        cached.content_type or "application/octet-stream",
                    )

                await self._raise_for_status(response, url)
                content_type = _media_type(response)
                if content_type != "image/png":
                    raise _invalid_response(response)
                payload = await _read_limited(response, _MAX_IMAGE_BYTES)
                self.last_response_bytes = len(payload)
                self._completed_body_bytes += self.last_response_bytes
                if not await self.hass.async_add_executor_job(_is_radar_png, payload):
                    raise _invalid_response(response)
                metadata = _cache_metadata_from_response(response)
                if immutable and metadata.expires_at is None:
                    metadata = replace(
                        metadata, expires_at=metadata.fetched_at + timedelta(days=1)
                    )
        except TimeoutError:
            raise RainRadarApiTemporaryError(
                "Timed out fetching provider data", reason="timeout"
            ) from None
        except ClientError:
            raise RainRadarApiTemporaryError(
                "Error fetching provider data", reason="network"
            ) from None

        self._store_cache(
            cache_key, _CachedResponse(payload, metadata, len(payload), content_type)
        )
        return payload, metadata, content_type

    def _store_cache(self, cache_key: str, cached: _CachedResponse) -> None:
        """Store a bounded response cache entry."""
        if cached.metadata.no_store:
            self._cache.pop(cache_key, None)
            return
        self._cache[cache_key] = cached
        self._cache.move_to_end(cache_key)
        # Count decoded HTTP body bytes, not Python object overhead.
        size = sum(item.size for item in self._cache.values())
        while len(self._cache) > _MAX_CACHE_ENTRIES or size > _MAX_CACHE_BYTES:
            _, evicted = self._cache.popitem(last=False)
            size -= evicted.size

    async def _raise_for_status(
        self,
        response: ClientResponse,
        url: str,
        *,
        auth_required: bool = False,
    ) -> None:
        if response.status == 200:
            return
        if response.status == 203 and url in (
            MET_NO_LOCATIONFORECAST_COMPLETE_URL,
            MET_NO_NOWCAST_COMPLETE_URL,
        ):
            warned = self.hass.data.setdefault("rain_radar_api_version_warnings", set())
            if url not in warned:
                _LOGGER.warning(
                    "MET Norway reports a deprecated product version; check provider documentation before upgrading"
                )
                warned.add(url)
            # Keep the explicitly configured stable version; providers still
            # validate its payload. Never discover or select a beta endpoint.
            return

        text = ""
        if response.status in (400, 404, 429):
            # Only these statuses use a provider message for classification.
            text = (
                await _read_limited(response, _MAX_ERROR_BYTES, truncate=True)
            ).decode("utf-8", "replace")
        if response.status in (401, 403):
            if not auth_required:
                raise RainRadarApiTemporaryError(
                    f"Provider rejected the keyless request: HTTP {response.status}",
                    retry_after=_parse_retry_after(response.headers.get("Retry-After")),
                    status_code=response.status,
                    reason="request_rejected",
                )
            raise RainRadarApiAuthError(
                f"Provider rejected the request: HTTP {response.status}",
                status_code=response.status,
                reason="request_rejected",
            )
        if response.status == 429:
            reason = _rate_limit_reason(text)
            message = (
                "Provider temporarily busy: HTTP 429"
                if reason == "server_busy"
                else "Provider rate limited the request"
            )
            raise RainRadarApiRateLimitedError(
                message,
                retry_after=_parse_retry_after(response.headers.get("Retry-After")),
                status_code=response.status,
                reason=reason,
            )
        if response.status in (408, 425) or 500 <= response.status < 600:
            _LOGGER.debug(
                "Provider request temporarily failed: status=%s",
                response.status,
            )
            raise RainRadarApiTemporaryError(
                f"Provider temporarily unavailable: HTTP {response.status}",
                status_code=response.status,
                reason="server_error" if response.status >= 500 else "http_error",
                retry_after=_parse_retry_after(response.headers.get("Retry-After")),
            )

        _LOGGER.debug(
            "Provider request failed: status=%s",
            response.status,
        )
        raise RainRadarApiError(
            f"Provider returned HTTP {response.status}",
            status_code=response.status,
            reason="outside_coverage"
            if response.status in (400, 404)
            and any(
                phrase in text.lower()
                for phrase in (
                    "outside coverage",
                    "outside the coverage",
                    "outside the geographical",
                    "outside the domain",
                    "out of bounds",
                )
            )
            else "http_error",
        )


def _media_type(response: ClientResponse) -> str:
    """Ignore parameters, never forward an arbitrary upstream media type."""
    return response.headers.get("Content-Type", "").partition(";")[0].strip().lower()


def _invalid_response(response: ClientResponse) -> RainRadarApiTemporaryError:
    return RainRadarApiTemporaryError(
        "Invalid provider response",
        status_code=response.status,
        reason="invalid_response",
        retry_after=_parse_retry_after(response.headers.get("Retry-After")),
    )


async def _read_limited(
    response: ClientResponse, limit: int, *, truncate: bool = False
) -> bytes:
    """Limit bytes after aiohttp decompression, including chunked responses."""
    body = bytearray()
    async for chunk in response.content.iter_chunked(min(64 * 1024, limit + 1)):
        remaining = limit - len(body)
        if len(chunk) > remaining:
            if not truncate:
                raise _invalid_response(response)
            body.extend(chunk[:remaining])
            break
        body.extend(chunk)
        if truncate and len(body) == limit:
            break
    return bytes(body)


def _is_radar_png(body: bytes) -> bool:
    """Check PNG framing and dimensions without decoding pixels on the event loop."""
    if (
        not body.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
        or not body.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")
        or len(body) < 57
    ):
        return False
    width = int.from_bytes(body[16:20])
    height = int.from_bytes(body[20:24])
    if not 0 < width * height <= _MAX_IMAGE_PIXELS:
        return False
    try:
        with Image.open(BytesIO(body), formats=["PNG"]) as image:
            image.verify()
    except (
        OSError,
        SyntaxError,
        ValueError,
        IndexError,
        OverflowError,
        Image.DecompressionBombError,
    ):
        return False
    return True


def _rate_limit_reason(body: str) -> str:
    """Distinguish DMI's known busy response from other HTTP 429 responses."""
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        return "rate_limited"
    if (
        isinstance(payload, dict)
        and payload.get("message") == "Server is busy. Please try again later."
    ):
        return "server_busy"
    return "rate_limited"


def _cache_metadata_from_response(response: ClientResponse) -> CacheMetadata:
    now = datetime.now(UTC)
    expires_at = _parse_expires(response.headers.get("Expires"))
    directives = ",".join(
        value
        for name, value in response.headers.items()
        if name.lower() == "cache-control"
    ).lower()
    max_age = _parse_cache_control_max_age(directives)
    if max_age is not None:
        try:
            age = max(0, int(response.headers.get("Age", "0")))
        except ValueError:
            age = 0
        try:
            expires_at = now + timedelta(seconds=max(0, max_age - age))
        except OverflowError:
            expires_at = None
    if "no-cache" in directives or "no-store" in directives:
        expires_at = now

    return CacheMetadata(
        fetched_at=now,
        expires_at=expires_at,
        etag=response.headers.get("ETag"),
        last_modified=response.headers.get("Last-Modified"),
        from_cache=False,
        no_store="no-store" in directives,
        no_cache="no-cache" in directives,
    )


def _validated_cache_metadata(
    response: ClientResponse,
    cached: CacheMetadata,
) -> CacheMetadata:
    """Merge cache headers after a successful conditional validation."""
    metadata = _cache_metadata_from_response(response)
    no_cache = metadata.no_cache or (
        "Cache-Control" not in response.headers and cached.no_cache
    )
    expires_at = metadata.fetched_at if no_cache else metadata.expires_at
    if (
        expires_at is None
        and cached.expires_at is not None
        and cached.expires_at > metadata.fetched_at
    ):
        expires_at = cached.expires_at

    return CacheMetadata(
        fetched_at=metadata.fetched_at,
        expires_at=expires_at,
        etag=metadata.etag or cached.etag,
        last_modified=metadata.last_modified or cached.last_modified,
        from_cache=True,
        no_store=metadata.no_store or cached.no_store,
        no_cache=no_cache,
    )


def _parse_expires(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    except TypeError, ValueError, OverflowError:
        return None


def _parse_cache_control_max_age(value: str | None) -> int | None:
    if not value:
        return None
    for part in value.split(","):
        key, _, raw_value = part.strip().partition("=")
        if key.lower() != "max-age" or not raw_value:
            continue
        try:
            return max(0, int(raw_value))
        except ValueError:
            return None
    return None


def _parse_retry_after(value: str | None) -> float | None:
    """Parse Retry-After delta seconds or an HTTP date."""
    if not value:
        return None
    try:
        delay = float(value)
    except ValueError:
        pass
    else:
        if not math.isfinite(delay):
            return None
        delay = max(0.0, delay)
        try:
            datetime.now(UTC) + timedelta(seconds=delay)
        except OverflowError:
            return None
        return delay

    try:
        retry_at = parsedate_to_datetime(value)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        return max(0.0, (retry_at.astimezone(UTC) - datetime.now(UTC)).total_seconds())
    except TypeError, ValueError, OverflowError:
        return None
