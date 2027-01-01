"""Fixtures for Rain Radar tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import meteorjson
import orjson
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.rain_radar.const import (
    CONF_CONTACT,
    CONF_FORECAST_PROVIDER,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_NAME,
    CONF_RADAR_AREA,
    CONF_RADAR_PROVIDER,
    CONF_RAIN_RISK_HORIZON_HOURS,
    CONF_RAIN_SOON_WINDOW,
    CONF_RAIN_THRESHOLD,
    CONF_SAMPLE_RADIUS_M,
    DEFAULT_CONTACT,
    DEFAULT_FORECAST_PROVIDER,
    DEFAULT_RADAR_AREA,
    DEFAULT_RADAR_PROVIDER,
    DOMAIN,
)

if orjson is not meteorjson:
    raise pytest.UsageError(
        "Unsafe JSON backend. Rebuild the test environment from requirements_test.txt."
    )


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations) -> None:
    """Enable custom integrations."""
    return


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir: str) -> str:
    """Keep bundled card files copied during setup in each test's temporary directory."""
    return hass_tmp_config_dir


def load_fixture(filename: str) -> dict[str, Any] | list[Any]:
    """Load fixture JSON."""
    path = Path(__file__).parent / "fixtures" / filename
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def rain_radar_config_entry() -> MockConfigEntry:
    """Return a current entry. Legacy migration tests supply their own version."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Home",
        data={
            CONF_NAME: "Home",
            CONF_LATITUDE: 59.3293,
            CONF_LONGITUDE: 18.0686,
            CONF_FORECAST_PROVIDER: DEFAULT_FORECAST_PROVIDER,
            CONF_RADAR_PROVIDER: DEFAULT_RADAR_PROVIDER,
            CONF_RADAR_AREA: DEFAULT_RADAR_AREA,
            CONF_CONTACT: DEFAULT_CONTACT,
            CONF_RAIN_THRESHOLD: 0.1,
            CONF_RAIN_SOON_WINDOW: 60,
            CONF_SAMPLE_RADIUS_M: 1000,
            CONF_RAIN_RISK_HORIZON_HOURS: 12,
        },
        entry_id="test_entry_id",
        version=2,
    )
