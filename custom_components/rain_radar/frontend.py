"""Frontend resource management for the Rain Radar card."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import json
import logging
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from homeassistant.components.lovelace.const import (
    CONF_RESOURCE_TYPE_WS,
    CONF_URL,
    LOVELACE_DATA,
)
from homeassistant.const import CONF_ID, CONF_TYPE, EVENT_COMPONENT_LOADED
from homeassistant.core import Event, HomeAssistant, callback

from .const import (
    CARD_CANONICAL_BASE_URL,
    CARD_FILENAME,
    CARD_LEGACY_BASE_URL,
    CARD_LOCAL_ASSET_DIR,
    CARD_WWW_DIR,
    FRONTEND_DATA_COMPONENT_LISTENER,
    FRONTEND_DATA_KEY,
)

_LOGGER = logging.getLogger(__name__)


def _card_file_path() -> Path:
    """Return absolute path to bundled card file."""
    return Path(__file__).resolve().parent / CARD_WWW_DIR / CARD_FILENAME


def _local_www_card_path(hass: HomeAssistant) -> Path:
    """Return target path for /local card serving."""
    return Path(hass.config.path("www")) / CARD_FILENAME


def _local_www_asset_path(hass: HomeAssistant, relative_path: Path) -> Path:
    """Return target path for /local integration assets."""
    return Path(hass.config.path("www")) / CARD_LOCAL_ASSET_DIR / relative_path


def _read_manifest_version() -> str:
    """Read integration version from manifest.json."""
    manifest_path = Path(__file__).resolve().parent / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except OSError, json.JSONDecodeError:
        return "0.0.0"
    return str(manifest.get("version", "0.0.0"))


def _card_mtime() -> int:
    """Read latest bundled frontend asset mtime."""
    www_path = Path(__file__).resolve().parent / CARD_WWW_DIR
    latest = 0
    for path in www_path.rglob("*"):
        if not path.is_file():
            continue
        try:
            latest = max(latest, int(path.stat().st_mtime))
        except OSError:
            continue
    return latest


def _read_file_bytes(path: Path) -> bytes:
    """Read bytes from a file."""
    return path.read_bytes()


def _write_file_bytes(path: Path, content: bytes) -> None:
    """Write bytes atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_bytes(content)
    tmp_path.replace(path)


def _copy_file_if_changed(source: Path, target: Path) -> bool:
    """Copy source to target when content differs."""
    source_bytes = _read_file_bytes(source)
    try:
        target_bytes = _read_file_bytes(target)
    except OSError:
        target_bytes = None

    if target_bytes == source_bytes:
        return False

    _write_file_bytes(target, source_bytes)
    return True


def _sync_vendor_assets_to_local_www(www_path: Path) -> int:
    """Sync bundled frontend vendor assets into /config/www."""
    source_root = Path(__file__).resolve().parent / CARD_WWW_DIR
    if not source_root.is_dir():
        return 0

    copied = 0
    for source in source_root.rglob("*"):
        if not source.is_file() or source.name == CARD_FILENAME:
            continue
        relative_path = source.relative_to(source_root)
        target = www_path / CARD_LOCAL_ASSET_DIR / relative_path
        if _copy_file_if_changed(source, target):
            copied += 1
    return copied


def _sync_frontend_assets_to_local_www(www_path: str) -> None:
    """Sync bundled frontend assets into /config/www."""
    source = _card_file_path()
    target = Path(www_path) / CARD_FILENAME

    if not source.is_file():
        _LOGGER.warning("Missing bundled card file: %s", source)
        return

    _copy_file_if_changed(source, target)
    _sync_vendor_assets_to_local_www(Path(www_path))


async def _async_sync_card_to_local_www(hass: HomeAssistant) -> None:
    """Sync bundled card file into /config/www."""
    await hass.async_add_executor_job(
        _sync_frontend_assets_to_local_www, hass.config.path("www")
    )


async def _async_sync_vendor_assets_to_local_www(hass: HomeAssistant) -> None:
    """Sync bundled frontend vendor assets into /config/www."""
    await hass.async_add_executor_job(
        _sync_vendor_assets_to_local_www, Path(hass.config.path("www"))
    )


async def _cache_key_for_dev(hass: HomeAssistant) -> str:
    """Build cache key from manifest version and card mtime."""
    version_task = hass.async_add_executor_job(_read_manifest_version)
    mtime_task = hass.async_add_executor_job(_card_mtime)
    version, mtime = await asyncio.gather(version_task, mtime_task)
    return f"{version}-{mtime}"


def _url_base(url: str) -> str:
    """Return URL without query or fragment."""
    split = urlsplit(url)
    return urlunsplit((split.scheme, split.netloc, split.path, "", ""))


def _url_with_version(base_url: str, cache_key: str) -> str:
    """Set the cache-busting query parameter."""
    split = urlsplit(base_url)
    query = dict(parse_qsl(split.query, keep_blank_values=True))
    query["v"] = cache_key
    return urlunsplit(
        (
            split.scheme,
            split.netloc,
            split.path,
            urlencode(query, doseq=True),
            split.fragment,
        )
    )


async def _async_get_lovelace_resources(hass: HomeAssistant):
    """Return Lovelace resource collection or None if unavailable."""
    lovelace_data = hass.data.get(LOVELACE_DATA)
    if lovelace_data is None:
        return None

    resources = getattr(lovelace_data, "resources", None)
    if resources is None:
        return None

    if (
        hasattr(resources, "loaded")
        and not resources.loaded
        and hasattr(resources, "async_load")
    ):
        await resources.async_load()
        resources.loaded = True

    return resources


async def _async_ensure_card_resource(hass: HomeAssistant) -> bool:
    """Create or update Lovelace module resource for the card."""
    cache_key = await _cache_key_for_dev(hass)
    desired_url = _url_with_version(CARD_LEGACY_BASE_URL, cache_key)

    try:
        resources = await _async_get_lovelace_resources(hass)
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Unable to load Lovelace resources: %s", err)
        resources = None

    if resources is None:
        _LOGGER.debug("Lovelace resources API unavailable for %s", desired_url)
        return False

    try:
        items: list[dict[str, Any]] = list(resources.async_items() or [])
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Unable to list Lovelace resources: %s", err)
        return False

    local_item = None
    canonical_item = None
    for item in items:
        url = item.get(CONF_URL)
        if not isinstance(url, str):
            continue
        base = _url_base(url)
        if base == CARD_LEGACY_BASE_URL:
            local_item = item
            break
        if base == CARD_CANONICAL_BASE_URL:
            canonical_item = item

    target = local_item or canonical_item
    if target is not None:
        if target.get(CONF_URL) == desired_url and target.get(CONF_TYPE) == "module":
            return True
        try:
            await resources.async_update_item(
                target[CONF_ID],
                {CONF_URL: desired_url, CONF_RESOURCE_TYPE_WS: "module"},
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Unable to update Lovelace resource: %s", err)
            return False
        return True

    try:
        await resources.async_create_item(
            {CONF_URL: desired_url, CONF_RESOURCE_TYPE_WS: "module"}
        )
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Unable to create Lovelace resource: %s", err)
        return False
    return True


def _async_component_loaded_listener(hass: HomeAssistant) -> Callable[[], None]:
    """Create listener for late Lovelace/frontend component startup."""

    @callback
    def _handle_component_loaded(event: Event) -> None:
        if event.data.get("component") not in ("lovelace", "frontend"):
            return
        hass.async_create_task(_async_ensure_card_resource(hass))

    return hass.bus.async_listen(EVENT_COMPONENT_LOADED, _handle_component_loaded)


async def async_setup_frontend(hass: HomeAssistant) -> None:
    """Sync the card file and ensure Lovelace resource registration."""
    state: dict[str, Any] = hass.data.setdefault(FRONTEND_DATA_KEY, {})
    try:
        cache_key = await _cache_key_for_dev(hass)
        if state.get("cache_key") != cache_key:
            await _async_sync_card_to_local_www(hass)
            if await _async_ensure_card_resource(hass):
                state["cache_key"] = cache_key
    except OSError:
        if not state.get("asset_error"):
            _LOGGER.warning(
                "Unable to install card assets; check www permissions and reload the integration"
            )
        state["asset_error"] = True
        return
    if state.pop("asset_error", False):
        _LOGGER.info("Card assets installed successfully")

    if state.get("setup_done"):
        return

    if FRONTEND_DATA_COMPONENT_LISTENER not in hass.data:
        hass.data[FRONTEND_DATA_COMPONENT_LISTENER] = _async_component_loaded_listener(
            hass
        )

    state["setup_done"] = True
