"""Check setup and options labels with Home Assistant's translation loader."""

import json
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.helpers.translation import async_get_translations
import pytest

from custom_components.rain_radar.const import DOMAIN


@pytest.mark.parametrize("language", ["da", "en", "fi", "nb", "sv"])
async def test_flow_labels(hass: HomeAssistant, language: str) -> None:
    """Load each form's own labels without relying on an English fallback."""
    directory = Path(__file__).parents[1] / "translations"
    localized = json.loads((directory / f"{language}.json").read_text(encoding="utf-8"))
    english = json.loads((directory / "en.json").read_text(encoding="utf-8"))
    for category, step in (("config", "user"), ("options", "init")):
        labels = localized[category]["step"][step]["data"]
        assert labels.keys() == english[category]["step"][step]["data"].keys()
        translations = await async_get_translations(hass, language, category, {DOMAIN})
        prefix = f"component.{DOMAIN}.{category}.step.{step}.data"
        for field, label in labels.items():
            assert label.strip()
            assert translations[f"{prefix}.{field}"] == label
