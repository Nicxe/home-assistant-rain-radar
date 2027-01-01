"""Regression tests for source status and stable arrival metadata."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from custom_components.rain_radar.coordinator import RainRadarCoordinator, _age
from custom_components.rain_radar.providers.models import (
    CoverageStatus,
    Location,
    PrecipitationForecast,
    RadarFrameSet,
    RainRadarOptions,
    RainRiskForecast,
)
from custom_components.rain_radar.providers.regnradar import (
    _latest_observed_frame_time,
    _parse_radar_frames,
)
from custom_components.rain_radar.sensor import _arrival_attrs


@pytest.mark.asyncio
async def test_outside_coverage_survives_incomplete_window(
    hass, rain_radar_config_entry
):
    provider = AsyncMock()
    provider.provider_id = "dmi"
    provider.provider_name = "DMI"
    provider.attribution = "DMI"
    provider.forecast_provider = provider
    provider.diagnostics = {}
    provider.last_success = None
    provider.last_error_type = None
    provider.last_error = None
    provider.backoff_until = None
    provider.radar_error_reason = None
    provider.radar_last_attempt = None
    provider.radar_last_success = None
    provider.radar_next_retry = None
    provider.async_get_precipitation_forecast.return_value = PrecipitationForecast(
        coverage_status=CoverageStatus.OUTSIDE_COVERAGE,
        window_complete=False,
        reason="outside_coverage",
    )
    provider.async_get_rain_risk.return_value = RainRiskForecast(
        max_probability=None, window_complete=False
    )
    provider.async_get_radar_frames.return_value = RadarFrameSet()
    coordinator = RainRadarCoordinator(
        hass,
        config_entry=rain_radar_config_entry,
        provider=provider,
        location=Location(0, 0),
        options=RainRadarOptions("", "dmi", "nordic", 0.1, 60, 1000, 12),
    )
    data = await coordinator._async_update_data()
    assert data.forecast_status.status == "outside_coverage"
    assert data.forecast_status.reason == "outside_coverage"


@pytest.mark.parametrize("kind", ["unknown", "new_product", "fcst"])
def test_unknown_frame_type_is_not_an_observation(kind):
    frames = _parse_radar_frames(
        "nordic",
        {
            "images": [
                {
                    "type": kind,
                    "time_utc": "2026-12-31T12:00:00Z",
                    "image_url": "https://api.regnradar.se/radar/file/test.png",
                }
            ]
        },
    )
    assert _latest_observed_frame_time(frames) is None


def test_future_source_time_is_unknown_not_zero_age():
    now = datetime(2026, 12, 31, tzinfo=UTC)
    assert _age(now + timedelta(hours=1), now) is None
    assert _age(now - timedelta(minutes=5), now) == 300


def test_absolute_arrival_is_anchored_to_calculation():
    from types import SimpleNamespace

    now = datetime(2026, 12, 31, 12, tzinfo=UTC)
    data = SimpleNamespace(
        updated_at=now, precipitation=PrecipitationForecast(rain_arrival_minutes=10)
    )
    assert _arrival_attrs(data)["arrival_time"] == "2026-12-31T12:10:00+00:00"
    data.precipitation = PrecipitationForecast()
    assert _arrival_attrs(data)["arrival_time"] is None
