"""Exercise operational counters without live provider requests."""

import asyncio
from datetime import timedelta
import json
from types import SimpleNamespace

import pytest

from custom_components.rain_radar import api
from custom_components.rain_radar.const import MET_NO_LOCATIONFORECAST_COMPLETE_URL
from custom_components.rain_radar.diagnostics import async_get_config_entry_diagnostics

from .test_api import PNG, _FailingSession, _Response, _SequenceSession


async def test_day_of_rate_limits_and_recovery(hass, monkeypatch, freezer):
    """Two simultaneous callers every five minutes and a one-hour retry delay."""
    session = _SequenceSession(
        *[
            _Response(429, headers={"Retry-After": "3600"}, body="private")
            for _ in range(24)
        ],
        _Response(200, payload=PNG, headers={"Cache-Control": "max-age=600"}),
    )
    monkeypatch.setattr(
        api.aiohttp_client, "async_get_clientsession", lambda hass: session
    )
    client = api.RainRadarApiClient(hass, "private@example.test")

    async def get():
        return await client.async_get_bytes("private", "https://example.test/private")

    for _ in range(288):
        failures = await asyncio.gather(get(), get(), return_exceptions=True)
        assert all(isinstance(e, api.RainRadarApiRateLimitedError) for e in failures)
        freezer.tick(timedelta(minutes=5))
    before = client.response_stats
    assert len(session.request_headers) == 24
    assert before["requests_started"] == 24
    assert before["http_status"] == {"429": 24}
    assert before["backoff_hits"] + before["shared_waits"] == 552
    assert before["failed_fetches"] == 24
    assert (await get())[0] == PNG
    assert (await get())[1].from_cache
    stats = client.response_stats
    assert stats["requests_started"] == 25
    assert stats["http_status"] == {"429": 24, "200": 1}
    assert stats["retries"] == 24
    assert stats["cache_hits"] == 1
    assert stats["completed_body_bytes"] == len(PNG)
    assert stats["in_flight"] == 0
    assert "private" not in json.dumps(stats)
    assert before["http_status"] == {"429": 24}


async def test_scheduled_traffic_and_conditional_responses(
    hass, monkeypatch, freezer, rain_radar_config_entry
):
    session = _SequenceSession(
        _Response(200, payload={"sample": 1}, headers={"ETag": "private"}),
        _Response(304),
    )
    monkeypatch.setattr(
        api.aiohttp_client, "async_get_clientsession", lambda hass: session
    )
    client = api.RainRadarApiClient(hass, "")

    async def get():
        return await client.async_get_json(
            "private",
            MET_NO_LOCATIONFORECAST_COMPLETE_URL,
            params={"lat": 51.12345},
            minimum_interval=3600,
        )

    await get()
    await get()
    freezer.tick(timedelta(hours=2))
    await get()
    rain_radar_config_entry.runtime_data = SimpleNamespace(
        coordinator=None,
        provider=SimpleNamespace(
            forecast_provider=SimpleNamespace(client=client, provider_id="met_no")
        ),
    )
    rain_radar_config_entry.add_to_hass(hass)
    http = (await async_get_config_entry_diagnostics(hass, rain_radar_config_entry))[
        "http"
    ]
    assert http["entry_forecast"]["requests_started"] == 0
    traffic = http["met_locationforecast_shared"]
    assert traffic["requests_started"] == 2
    assert traffic["http_status"] == {"200": 1, "304": 1}
    assert traffic["scheduled_hits"] == 1
    assert traffic["completed_body_bytes"] == len(json.dumps({"sample": 1}))
    assert all(
        value not in json.dumps(http) for value in ("private", "51.12345", "https://")
    )


async def test_timeout_without_response_has_no_http_code(hass, monkeypatch):
    monkeypatch.setattr(
        api.aiohttp_client, "async_get_clientsession", lambda hass: _FailingSession()
    )
    client = api.RainRadarApiClient(hass, "")
    with pytest.raises(api.RainRadarApiTemporaryError):
        await client.async_get_json("test", "https://example.test")
    assert client.response_stats["http_status"] == {}
    assert client.response_stats["requests_started"] == 1
    assert client.response_stats["failed_fetches"] == 1


async def test_window_counts_include_outages_and_independent_recovery(
    hass, rain_radar_config_entry, freezer
):
    """Count unavailable cycles even when Core keeps the last delivered data."""
    from datetime import UTC, datetime
    from unittest.mock import AsyncMock

    from custom_components.rain_radar.coordinator import RainRadarCoordinator
    from custom_components.rain_radar.providers.models import (
        CoverageStatus,
        Location,
        PrecipitationForecast,
        RadarFrame,
        RadarFrameSet,
        RainRadarOptions,
        RainRiskForecast,
    )

    from .test_coordinator import FakeProvider

    provider = FakeProvider()
    provider.async_get_precipitation_forecast = AsyncMock(
        side_effect=[
            PrecipitationForecast(
                current_precipitation=0,
                window_complete=True,
                coverage_status=CoverageStatus.OK,
            ),
            api.RainRadarApiTemporaryError("private"),
            PrecipitationForecast(window_complete=False, is_stale=True),
            PrecipitationForecast(
                current_precipitation=0,
                window_complete=True,
                coverage_status=CoverageStatus.OK,
            ),
        ]
    )
    provider.async_get_rain_risk = AsyncMock(
        side_effect=[
            RainRiskForecast(45, window_complete=False),
            api.RainRadarApiTemporaryError("private"),
            RainRiskForecast(30, window_complete=True),
            RainRiskForecast(None, coverage_status=CoverageStatus.OUTSIDE_COVERAGE),
        ]
    )
    now = datetime.now(UTC)
    radar = RadarFrameSet(
        frames=[RadarFrame("a", now, "private", "a")],
        latest_time=now,
        coverage_status=CoverageStatus.OK,
    )
    provider.async_get_radar_frames = AsyncMock(
        side_effect=[radar, api.RainRadarApiTemporaryError("private"), radar, radar]
    )
    coordinator = RainRadarCoordinator(
        hass,
        config_entry=rain_radar_config_entry,
        provider=provider,
        location=Location(59, 18),
        options=RainRadarOptions("", "met_no", "nordic", 0.1, 60, 1000, 12),
    )
    rain_radar_config_entry.runtime_data = SimpleNamespace(
        provider=provider, coordinator=coordinator
    )
    rain_radar_config_entry.add_to_hass(hass)
    for minutes, success in [(0, True), (5, False), (31, True), (5, True)]:
        freezer.tick(timedelta(minutes=minutes))
        await coordinator.async_refresh()
        assert coordinator.last_update_success is success
        export = await async_get_config_entry_diagnostics(hass, rain_radar_config_entry)
        products = export["updates"]
        if not success:
            assert all(p["latest"] == "unavailable" for p in products.values())
    assert products["precipitation"]["counts"] == {
        "complete": 2,
        "unavailable": 1,
        "stale": 1,
    }
    assert products["rain_risk"]["counts"] == {
        "partial": 1,
        "unavailable": 1,
        "complete": 1,
        "outside_coverage": 1,
    }
    assert products["radar"]["counts"] == {"ok": 1, "unavailable": 1, "stale": 2}
    assert products["rain_risk"]["last_recovery_seconds"] == 31 * 60
    assert products["precipitation"]["last_recovery_seconds"] == 36 * 60
    assert products["radar"]["last_recovery_seconds"] is None
    assert "private" not in json.dumps(products)


async def test_image_queue_timeout_is_not_an_http_attempt(hass, monkeypatch):
    """An exhausted queue times out before a session call is possible."""
    session = _SequenceSession()
    monkeypatch.setattr(
        api.aiohttp_client, "async_get_clientsession", lambda hass: session
    )
    hass.data[api._IMAGE_SLOTS] = asyncio.Semaphore(0)
    client = api.RainRadarApiClient(hass, "")
    with pytest.raises(api.RainRadarApiTemporaryError):
        await client.async_get_bytes(
            "image", "https://example.test/a.png", request_timeout=0
        )
    assert session.request_headers == []
    assert client.response_stats["requests_started"] == 0
    assert client.response_stats["failed_fetches"] == 1
    assert client.response_stats["in_flight"] == 0
