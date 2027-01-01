"""Tests for Rain Radar HTTP views."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from homeassistant.auth.permissions import OwnerPermissions
from homeassistant.components.http.auth import STORAGE_KEY
from homeassistant.components.http.const import KEY_HASS_USER
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry, MockGroup

from custom_components.rain_radar.const import DOMAIN
from custom_components.rain_radar.providers.models import (
    CacheMetadata,
    CoverageStatus,
    Location,
    ProviderStatus,
    RadarBounds,
    RadarFrame,
    RadarFrameSet,
    SourceStatus,
)
from custom_components.rain_radar.views import (
    RainRadarFrameImageView,
    RainRadarFramesView,
    async_register_http_views,
)


class FakeRequest(dict):
    """Minimal request object for direct view calls."""

    def __init__(self, hass) -> None:
        super().__init__({KEY_HASS_USER: SimpleNamespace(permissions=OwnerPermissions)})
        self.app = {"hass": hass}


class FakeImageClient:
    """Fake image client."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def async_get_bytes(self, cache_key, url, **kwargs):
        """Return a fake PNG payload."""
        self.calls.append((cache_key, url))
        return b"png", CacheMetadata(), "image/png"


def _runtime_data():
    frame = RadarFrame(
        frame_id="regnradar-nordic-obs-test",
        time=datetime(2026, 6, 28, 8, tzinfo=UTC),
        source_url="https://api.regnradar.se/radar/file/test.png",
        image_cache_key="regnradar_radar_image_test",
    )
    data = SimpleNamespace(
        radar_status=SourceStatus(status="ok"),
        forecast_status=SourceStatus(status="ok"),
        provider_status=ProviderStatus(
            provider_id="regnradar",
            provider_name="Regnradar",
            attribution=(
                "Radar imagery from Regnradar/Vackertväder; forecast data from "
                "MET Norway"
            ),
        ),
        location=Location(latitude=59.3293, longitude=18.0686),
        options=SimpleNamespace(forecast_provider="met_no", radar_area="sweden"),
        radar_frames=RadarFrameSet(
            frames=[frame],
            bounds=RadarBounds(
                south=52.295184,
                west=3.448806,
                north=71.520959,
                east=40.837085,
            ),
            latest_time=frame.time,
            attribution="Radar imagery from Regnradar/Vackertväder",
            coverage_status=CoverageStatus.OK,
        ),
    )
    image_client = FakeImageClient()
    return SimpleNamespace(
        client=image_client,
        coordinator=SimpleNamespace(data=data, last_update_success=True),
    )


async def test_frames_view_returns_signed_image_url_without_source_url(
    hass,
    rain_radar_config_entry,
) -> None:
    """Test frame metadata only exposes signed HA image URLs."""
    hass.data[STORAGE_KEY] = "test-refresh-token"
    rain_radar_config_entry.runtime_data = _runtime_data()
    rain_radar_config_entry.add_to_hass(hass)

    response = await RainRadarFramesView().get(
        FakeRequest(hass),
        rain_radar_config_entry.entry_id,
    )
    payload = response.text

    assert response.status == 200
    assert f"/api/{DOMAIN}/{rain_radar_config_entry.entry_id}/frames/" in payload
    assert "image_url" in payload
    assert "source_url" not in payload
    assert "https://api.met.no" not in payload
    assert "https://api.regnradar.se" not in payload
    assert "bounds" in payload
    assert "overlay_mode" in payload
    assert '"radar_provider":"regnradar"' in payload
    assert '"radar_area":"sweden"' in payload
    assert '"forecast_provider":"met_no"' in payload
    assert '"frame_types":["image"]' in payload
    assert '"has_forecast_frames":false' in payload
    assert "regnradar" in payload


async def test_frame_image_view_rejects_unknown_frame_id(
    hass,
    rain_radar_config_entry,
) -> None:
    """Test image view does not proxy arbitrary frame IDs."""
    rain_radar_config_entry.runtime_data = _runtime_data()
    rain_radar_config_entry.add_to_hass(hass)

    response = await RainRadarFrameImageView().get(
        FakeRequest(hass),
        rain_radar_config_entry.entry_id,
        "unknown-frame",
    )

    assert response.status == 404
    assert rain_radar_config_entry.runtime_data.client.calls == []


async def test_frame_image_view_fetches_known_frame(
    hass,
    rain_radar_config_entry,
) -> None:
    """Test image view fetches only the validated provider frame URL."""
    rain_radar_config_entry.runtime_data = _runtime_data()
    rain_radar_config_entry.add_to_hass(hass)

    response = await RainRadarFrameImageView().get(
        FakeRequest(hass),
        rain_radar_config_entry.entry_id,
        "regnradar-nordic-obs-test",
    )

    assert response.status == 200
    assert response.content_type == "image/png"
    assert rain_radar_config_entry.runtime_data.client.calls == [
        (
            "regnradar_radar_image_test",
            "https://api.regnradar.se/radar/file/test.png",
        )
    ]


async def test_metadata_view_during_reload_returns_controlled_unavailability(
    hass, rain_radar_config_entry
):
    """A registered entry can temporarily lack runtime_data during reload."""
    rain_radar_config_entry.add_to_hass(hass)
    assert not hasattr(rain_radar_config_entry, "runtime_data")
    response = await RainRadarFramesView().get(
        FakeRequest(hass), rain_radar_config_entry.entry_id
    )
    assert response.status == 503
    assert "temporarily unavailable" in response.text


async def test_image_view_during_reload_returns_controlled_unavailability(
    hass, rain_radar_config_entry
):
    """A signed image request during reload must not raise AttributeError."""
    rain_radar_config_entry.add_to_hass(hass)
    assert not hasattr(rain_radar_config_entry, "runtime_data")
    response = await RainRadarFrameImageView().get(
        FakeRequest(hass), rain_radar_config_entry.entry_id, "previous-frame"
    )
    assert response.status == 503
    assert "temporarily unavailable" in response.text


async def test_total_update_failure_does_not_sign_old_frames(
    hass, rain_radar_config_entry
):
    runtime = _runtime_data()
    runtime.coordinator.last_update_success = False
    rain_radar_config_entry.runtime_data = runtime
    rain_radar_config_entry.add_to_hass(hass)
    response = await RainRadarFramesView().get(
        FakeRequest(hass), rain_radar_config_entry.entry_id
    )
    assert response.status == 503
    assert "authSig" not in response.text
    response = await RainRadarFrameImageView().get(
        FakeRequest(hass), rain_radar_config_entry.entry_id, "regnradar-nordic-obs-test"
    )
    assert response.status == 503
    assert not runtime.client.calls


async def test_image_failure_returns_controlled_unavailability(
    hass, rain_radar_config_entry
):
    from unittest.mock import AsyncMock

    from custom_components.rain_radar.api import RainRadarApiTemporaryError

    runtime = _runtime_data()
    runtime.client.async_get_bytes = AsyncMock(
        side_effect=RainRadarApiTemporaryError("private-provider-response")
    )
    rain_radar_config_entry.runtime_data = runtime
    rain_radar_config_entry.add_to_hass(hass)
    response = await RainRadarFrameImageView().get(
        FakeRequest(hass), rain_radar_config_entry.entry_id, "regnradar-nordic-obs-test"
    )
    assert response.status == 503
    assert "private-provider-response" not in response.text


async def test_http_card_access_follows_location_and_current_permissions(
    hass,
    hass_client_no_auth,
    hass_access_token,
    hass_read_only_user,
    hass_read_only_access_token,
):
    """Use Core's actual HTTP auth and signing, including a policy change."""
    assert await async_setup_component(hass, "http", {"http": {}})
    async_register_http_views(hass)
    registry = er.async_get(hass)
    entries = []
    for name in ("north", "south"):
        entry = MockConfigEntry(domain=DOMAIN, title=name)
        entry.runtime_data = _runtime_data()
        entry.add_to_hass(hass)
        enabled = registry.async_get_or_create(
            "sensor",
            DOMAIN,
            f"{entry.entry_id}_latest_radar_time",
            config_entry=entry,
            suggested_object_id=f"{name}_renamed",
        )
        registry.async_get_or_create(
            "binary_sensor",
            DOMAIN,
            f"{entry.entry_id}_rain_soon",
            config_entry=entry,
            disabled_by=er.RegistryEntryDisabler.USER,
        )
        entries.append((entry, enabled.entity_id))
    (north, allowed), (south, _) = entries
    first = f"/api/{DOMAIN}/{north.entry_id}/frames"
    second = f"/api/{DOMAIN}/{south.entry_id}/frames"
    client = await hass_client_no_auth()
    admin = {"Authorization": f"Bearer {hass_access_token}"}
    reader = {"Authorization": f"Bearer {hass_read_only_access_token}"}
    assert (await client.get(first)).status == 401
    assert (await client.get(second, headers=admin)).status == 200
    assert (await client.get(second, headers=reader)).status == 200
    # Use Core's group changes and permission cache with an isolated test group.
    group = MockGroup(name="North only")
    group.policy = {"entities": {"entity_ids": {allowed: {"read": True}}}}
    group.add_to_hass(hass)
    await hass.auth.async_update_user(hass_read_only_user, group_ids=[group.id])
    response = await client.get(first, headers=reader)
    assert response.status == 200
    assert response.headers["Cache-Control"] == "no-store"
    image_url = (await response.json())["frames"][0]["image_url"]
    image = await client.get(image_url)
    assert image.status == 200
    assert image.headers["Cache-Control"] == "no-store"
    denied = await client.get(second, headers=reader)
    assert denied.status == 404
    assert "location" not in await denied.text()
    assert (
        await client.get(f"{second}/regnradar-nordic-obs-test/image", headers=reader)
    ).status == 404
    assert not south.runtime_data.client.calls

    await hass.auth.async_update_user(hass_read_only_user, group_ids=[])
    assert (await client.get(first, headers=reader)).status == 404
    assert (await client.get(image_url)).status == 404
    assert len(north.runtime_data.client.calls) == 1
    await hass.auth.async_update_user(hass_read_only_user, group_ids=[group.id])
    assert (await client.get(first, headers=reader)).status == 200
    assert (await client.get(second, headers=reader)).status == 404

    # The metadata aggregates the whole location. A partial grant must not
    # reveal coordinates or mint fresh links. Re-check even an existing link.
    extra = registry.async_get_or_create("sensor", DOMAIN, "new", config_entry=north)
    assert (await client.get(first, headers=reader)).status == 404
    assert (await client.get(image_url)).status == 404
    assert len(north.runtime_data.client.calls) == 1
    registry.async_remove(extra.entity_id)
    registry.async_remove(allowed)
    assert (await client.get(first, headers=reader)).status == 404
    assert (await client.get(image_url)).status == 404


async def test_image_read_rechecks_grant_when_awaiting_provider(
    hass, rain_radar_config_entry
):
    """Revocation while fetching must not send the completed image."""
    request = FakeRequest(hass)
    runtime = _runtime_data()
    rain_radar_config_entry.runtime_data = runtime
    rain_radar_config_entry.add_to_hass(hass)

    async def fetch(*args, **kwargs):
        request.pop(KEY_HASS_USER)
        return b"png", CacheMetadata(), "image/png"

    runtime.client.async_get_bytes = fetch
    response = await RainRadarFrameImageView().get(
        request, rain_radar_config_entry.entry_id, "regnradar-nordic-obs-test"
    )
    assert response.status == 404
    assert response.content_type == "application/json"


@pytest.mark.parametrize(
    ("cache", "expected"),
    [
        (CacheMetadata(), "private, max-age=60"),
        (CacheMetadata(no_store=True), "no-store"),
        (
            CacheMetadata(no_cache=True, expires_at=datetime(2026, 1, 1, tzinfo=UTC)),
            "private, no-cache",
        ),
        (CacheMetadata(no_store=True, no_cache=True), "no-store"),
    ],
)
async def test_image_cache_policy_is_passed_to_browser(
    hass, rain_radar_config_entry, cache, expected
):
    runtime = _runtime_data()
    rain_radar_config_entry.runtime_data = runtime
    rain_radar_config_entry.add_to_hass(hass)

    async def fetch(*args, **kwargs):
        return b"png", cache, "image/png"

    runtime.client.async_get_bytes = fetch
    response = await RainRadarFrameImageView().get(
        FakeRequest(hass), rain_radar_config_entry.entry_id, "regnradar-nordic-obs-test"
    )
    assert response.status == 200
    assert response.headers["Cache-Control"] == expected
    assert response.headers["X-Content-Type-Options"] == "nosniff"


async def test_image_read_rejects_replaced_runtime(hass, rain_radar_config_entry):
    """Do not return the previous location when options reload mid-request."""
    runtime = _runtime_data()
    rain_radar_config_entry.runtime_data = runtime
    rain_radar_config_entry.add_to_hass(hass)

    async def fetch(*args, **kwargs):
        rain_radar_config_entry.runtime_data = _runtime_data()
        return b"png", CacheMetadata(), "image/png"

    runtime.client.async_get_bytes = fetch
    response = await RainRadarFrameImageView().get(
        FakeRequest(hass), rain_radar_config_entry.entry_id, "regnradar-nordic-obs-test"
    )
    assert response.status == 503
    assert response.content_type == "application/json"
