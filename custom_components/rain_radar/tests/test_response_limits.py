"""Streaming response limits, media validation and image scheduling."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.rain_radar import api
from custom_components.rain_radar.api import RainRadarApiClient, RainRadarApiError
from custom_components.rain_radar.providers.regnradar import _normalize_image_url

from .test_api import PNG, _Response, _SequenceSession

IMAGE = "https://api.regnradar.se/radar/file/observation.png"


def _client(hass, monkeypatch, *responses):
    session = _SequenceSession(*responses)
    monkeypatch.setattr(
        api.aiohttp_client, "async_get_clientsession", lambda hass: session
    )
    return RainRadarApiClient(hass, ""), session


@pytest.mark.parametrize("method", ["async_get_json", "async_get_bytes"])
async def test_redirect_is_not_followed(hass, monkeypatch, method):
    client, session = _client(
        hass,
        monkeypatch,
        _Response(302, headers={"Location": "https://other.invalid/file"}),
    )
    with pytest.raises(RainRadarApiError):
        await getattr(client, method)("frame", IMAGE)
    assert session.redirects == [False]
    assert not client._cache


@pytest.mark.parametrize(
    "suffix",
    [
        "../other.png",
        "%2e%2e/other.png",
        "a%2fb.png",
        "a\\b.png",
        "a.png#fragment",
        "a.png\n",
    ],
)
def test_image_paths_cannot_leave_provider_file_directory(suffix):
    assert _normalize_image_url("https://api.regnradar.se/radar/file/" + suffix) is None


@pytest.mark.parametrize(
    ("body", "mime"),
    [
        (b"<html>not an image</html>", "image/png"),
        (PNG, "text/html"),
        (PNG[:26], "image/png"),
        (PNG[:45] + b"xx" + PNG[47:], "image/png"),
        (PNG[:16] + bytes.fromhex("ffffffff") + PNG[20:], "image/png"),
    ],
)
async def test_invalid_images_are_never_cached(hass, monkeypatch, body, mime):
    client, _ = _client(
        hass, monkeypatch, _Response(200, payload=body, headers={"Content-Type": mime})
    )
    with pytest.raises(RainRadarApiError) as error:
        await client.async_get_bytes("frame", IMAGE)
    assert error.value.reason == "invalid_response"
    assert not client._cache


@pytest.mark.parametrize(
    ("method", "setting", "mime"),
    [
        ("async_get_json", "_MAX_JSON_BYTES", "application/geo+json"),
        ("async_get_bytes", "_MAX_IMAGE_BYTES", "image/png"),
    ],
)
async def test_size_is_enforced_on_decoded_stream_even_with_small_length(
    hass, monkeypatch, method, setting, mime
):
    monkeypatch.setattr(api, setting, 128)
    oversized = _Response(
        200,
        payload=b" " * 250000,
        headers={"Content-Type": mime, "Content-Length": "1"},
    )
    client, _ = _client(hass, monkeypatch, oversized)
    with pytest.raises(RainRadarApiError) as error:
        await getattr(client, method)("item", IMAGE)
    assert error.value.reason == "invalid_response"
    assert 0 < oversized.consumed < 250000
    assert not client._cache


async def test_json_media_types_and_cache_headers(hass, monkeypatch):
    client, _ = _client(
        hass,
        monkeypatch,
        _Response(
            200,
            payload={"features": []},
            headers={
                "Content-Type": "application/geo+json; charset=UTF-8",
                "Cache-Control": "max-age=" + "9" * 50,
            },
        ),
        _Response(200, payload=[1], headers={"Content-Type": "application/json"}),
    )
    obj, metadata = await client.async_get_json("dmi", "https://example.test/data")
    assert obj == {"features": []}
    assert metadata.expires_at is None
    data, _ = await client.async_get_json("next", "https://example.test/data")
    assert data == [1]


async def test_large_error_keeps_retry_and_limits_body(hass, monkeypatch):
    response = _Response(429, body="x" * 250000, headers={"Retry-After": "1200"})
    client, _ = _client(hass, monkeypatch, response)
    with pytest.raises(api.RainRadarApiRateLimitedError) as error:
        await client.async_get_json("data", "https://example.test/data")
    assert error.value.retry_after == 1200
    assert 0 < response.consumed <= 8193
    assert client._failures["data"][1].__traceback__ is None


async def test_image_byte_limit_evicts_lru_not_freshly_touched(hass, monkeypatch):
    monkeypatch.setattr(api, "_MAX_CACHE_BYTES", len(PNG) * 2)
    client, session = _client(
        hass,
        monkeypatch,
        *[
            _Response(200, payload=PNG, headers={"Cache-Control": "max-age=60"})
            for _ in range(4)
        ],
    )
    for key in ["a", "b", "a", "c", "a", "b"]:
        await client.async_get_bytes(key, IMAGE)
    assert len(session.request_headers) == 4
    assert list(client._cache) == ["a", "b"]


async def test_image_requests_share_slots_but_do_not_block_forecasts(hass, monkeypatch):
    active = 0
    peak = 0
    waiting = asyncio.Event()
    release = asyncio.Event()

    class Delayed(_Response):
        async def __aenter__(self):
            nonlocal active, peak
            active += 1
            peak = max(active, peak)
            if active == 3:
                waiting.set()
            await release.wait()
            return self

        async def __aexit__(self, *args):
            nonlocal active
            active -= 1

    class Session:
        def get(self, url, **kwargs):
            if url == IMAGE:
                return Delayed(200, payload=PNG)
            return _Response(200, payload={"weather": "ok"})

    monkeypatch.setattr(
        api.aiohttp_client, "async_get_clientsession", lambda hass: Session()
    )
    clients = [RainRadarApiClient(hass, "") for _ in range(2)]
    tasks = [
        asyncio.create_task(clients[i % 2].async_get_bytes(str(i), IMAGE))
        for i in range(8)
    ]
    try:
        async with asyncio.timeout(2):
            await waiting.wait()
            result, _ = await clients[0].async_get_json(
                "data", "https://example.test/data"
            )
            assert result["weather"] == "ok"
    finally:
        release.set()
        await asyncio.gather(*tasks)
    assert peak == 3


async def test_no_store_on_image_revalidation_discards_body_and_validators(
    hass, monkeypatch
):
    client, session = _client(
        hass,
        monkeypatch,
        _Response(200, payload=PNG, headers={"ETag": "test"}),
        _Response(304, headers={"Cache-Control": "no-store"}),
        _Response(
            200, payload=PNG, headers={"Content-Type": "image/png; charset=binary"}
        ),
    )
    await client.async_get_bytes("frame", IMAGE)
    data, meta, _ = await client.async_get_bytes("frame", IMAGE)
    assert data == PNG
    assert meta.no_store
    assert "frame" not in client._cache
    _, metadata, mime = await client.async_get_bytes("frame", IMAGE, immutable=True)
    assert metadata.expires_at > datetime.now(UTC) + timedelta(hours=23)
    assert mime == "image/png"
    assert "If-None-Match" not in session.request_headers[-1]


async def test_no_cache_survives_304_and_respects_scheduled_refresh(
    hass, monkeypatch, freezer
):
    client, session = _client(
        hass,
        monkeypatch,
        _Response(
            200,
            payload={"value": 1},
            headers={"Cache-Control": "no-cache", "ETag": "v1"},
        ),
        _Response(304),
    )
    for _ in range(2):
        payload, _metadata = await client.async_get_json(
            "forecast", "https://example.test/data", minimum_interval=3600
        )
        assert payload["value"] == 1
        with pytest.raises(api.RainRadarApiTemporaryError) as err:
            await client.async_get_json(
                "forecast", "https://example.test/data", minimum_interval=3600
            )
        assert err.value.reason == "scheduled_refresh"
        freezer.tick(timedelta(hours=2))
    assert len(session.request_headers) == 2
    assert session.request_headers[-1]["If-None-Match"] == "v1"
