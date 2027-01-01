"""Diagnostics support for Rain Radar."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import RainRadarConfigEntry
from .const import (
    CONF_CONTACT,
    CONF_FORECAST_PROVIDER,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_RADAR_AREA,
    CONF_RADAR_PROVIDER,
    DEFAULT_FORECAST_PROVIDER,
    DEFAULT_RADAR_AREA,
    DEFAULT_RADAR_PROVIDER,
    MET_NO_LOCATIONFORECAST_COMPLETE_URL,
    PROVIDER_MET_NO,
)

TO_REDACT = {CONF_CONTACT, CONF_LATITUDE, CONF_LONGITUDE, "title", "name", "unique_id"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: RainRadarConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    data = dict(entry.data)
    options = dict(entry.options)

    runtime_data = getattr(entry, "runtime_data", None)
    coordinator = runtime_data.coordinator if runtime_data else None
    coordinator_data = coordinator.data if coordinator else None
    runtime_provider = runtime_data.provider if runtime_data else None
    forecast_provider = getattr(
        runtime_provider,
        "forecast_provider",
        runtime_provider,
    )
    forecast_request = getattr(forecast_provider, "diagnostics", {})

    scheduled = (
        hass.data.get("rain_radar_scheduled_json", {}).get(
            MET_NO_LOCATIONFORECAST_COMPLETE_URL
        )
        if getattr(forecast_provider, "provider_id", None) == PROVIDER_MET_NO
        else None
    )

    return async_redact_data(
        {
            "entry": {
                "title": entry.title,
                "data": data,
                "options": options,
            },
            "updates": getattr(coordinator, "update_stats", None),
            "http": {
                "radar_metadata": getattr(
                    getattr(runtime_provider, "client", None), "response_stats", None
                ),
                "radar_images": getattr(
                    getattr(runtime_data, "client", None), "response_stats", None
                ),
                "met_locationforecast_shared": getattr(
                    scheduled, "response_stats", None
                ),
                "entry_forecast": getattr(
                    getattr(forecast_provider, "client", None), "response_stats", None
                ),
            },
            "provider": {
                "id": coordinator_data.provider_status.provider_id
                if coordinator_data
                else None,
                "name": coordinator_data.provider_status.provider_name
                if coordinator_data
                else None,
                "coverage_status": coordinator_data.provider_status.coverage_status.value
                if coordinator_data
                else None,
                "health": coordinator_data.provider_status.health.value
                if coordinator_data
                else None,
                "radar_provider": DEFAULT_RADAR_PROVIDER
                if coordinator_data
                else data.get(CONF_RADAR_PROVIDER, DEFAULT_RADAR_PROVIDER),
                "radar_area": coordinator_data.options.radar_area
                if coordinator_data
                else data.get(CONF_RADAR_AREA, DEFAULT_RADAR_AREA),
                "forecast_provider": coordinator_data.options.forecast_provider
                if coordinator_data
                else data.get(CONF_FORECAST_PROVIDER, DEFAULT_FORECAST_PROVIDER),
                "radar_coverage_status": coordinator_data.radar_frames.coverage_status.value
                if coordinator_data
                else None,
                "last_error": coordinator.last_error_type if coordinator else None,
                "forecast_request": forecast_request,
                "radar_status": coordinator_data.radar_status.as_dict()
                if coordinator_data
                else None,
                "forecast_status": coordinator_data.forecast_status.as_dict()
                if coordinator_data
                else None,
            },
            "data": {
                "last_update_success": coordinator.last_update_success
                if coordinator
                else None,
                "updated_at": coordinator_data.updated_at.isoformat()
                if coordinator_data
                else None,
                "precipitation_sample_count": len(
                    coordinator_data.precipitation.samples
                )
                if coordinator_data
                else 0,
                "rain_risk_hour_count": len(coordinator_data.rain_risk.hourly)
                if coordinator_data
                else 0,
                "radar_frame_count": len(coordinator_data.radar_frames.frames)
                if coordinator_data
                else 0,
            },
        },
        TO_REDACT,
    )
