# Rain Radar


[![GitHub Sponsors](https://img.shields.io/badge/Support-GitHub%20Sponsors-30363d?logo=github)](https://github.com/sponsors/Nicxe) [![Buy me a Coffee](https://img.shields.io/badge/Alternative-Buy%20me%20a%20coffee-fdd734?logo=buy-me-a-coffee)](https://buymeacoffee.com/niklasv)

[![Last commit](https://img.shields.io/github/last-commit/Nicxe/home-assistant-rain-radar)](#) [![Version](https://img.shields.io/github/v/release/Nicxe/home-assistant-rain-radar)](#) ![GitHub Downloads (all assets, latest release)](https://img.shields.io/github/downloads/nicxe/home-assistant-rain-radar/latest/total)


Rain Radar is a custom Home Assistant integration for Nordic rain monitoring. It combines Regnradar radar imagery with selectable MET Norway, SMHI, or DMI point forecasts so dashboards and automations can answer practical questions such as whether it is raining now, whether rain is expected soon, and how high the rain risk is in the next hours.

<img width="530" height="648" alt="CleanShot 2026-07-04 at 22 34 34" src="https://github.com/user-attachments/assets/5b2c69a7-7c76-49da-8550-0c17a5ca82ce" />


The integration includes Home Assistant entities, a config flow, options flow, diagnostics, localized Home Assistant setup text, authenticated radar image endpoints, and a bundled Lovelace dashboard card.

## Features

- Monitor current rain intensity at a configured location.
- Detect when rain is expected inside a configurable look-ahead window.
- Estimate how many minutes remain until rain arrives.
- Track the highest forecast rain probability for the configured horizon.
- Show radar frames, coverage, forecast markers, and location context in the bundled dashboard card.
- Use radar coverage, data age, provider status, and latest radar time as diagnostic signals.
- Configure one or more locations through the Home Assistant UI.
- Keep the card bundled with the integration, with no separate frontend repository required.

## Data Sources

Radar imagery always comes from [Regnradar/Vackertväder](https://regnradar.se/). Forecast-based entities can use open data from [MET Norway](https://api.met.no/), [SMHI](https://opendata.smhi.se/), or [DMI](https://www.dmi.dk/friedata/dokumentation-paa-engelsk/).

The radar source and forecast provider are separate settings:

| Setting | Choices | What it affects |
| --- | --- | --- |
| Radar source | Nordic, Sweden, Denmark | The map overlay and radar coverage shown in the card. All choices are fetched through Regnradar. |
| Forecast provider | MET Norway, SMHI, DMI | The Home Assistant precipitation, rain soon, rain arrival, and rain risk entities. |

The Nordic radar source uses MET frames through Regnradar and is the only radar source that can include radar forecast frames when Regnradar exposes them. The Sweden radar source uses SMHI radar frames through Regnradar and currently contains observed radar frames only. The Denmark radar source uses DMI radar frames through Regnradar and currently contains observed radar frames only.

### Provider limitations

Each forecast provider exposes different data, so the entities are normalized as far as possible but not identical in meaning.

| Provider | Best fit | Main limitations |
| --- | --- | --- |
| MET Norway | Default forecast provider and best match for the original rain-risk behavior. | Radar imagery still comes from Regnradar. MET point nowcast coverage is not available for every location, and radar forecast map frames are only available through the Nordic Regnradar source when Regnradar exposes them. |
| SMHI | Swedish point forecasts for rain now, rain soon, arrival, and rain risk. | SMHI forecast data is point/grid-point based and does not add radar forecast frames. The Sweden radar source through Regnradar is observed radar imagery only. |
| DMI | Denmark-focused point forecasts for rain now, rain soon, and arrival. | DMI does not expose the same general `probability_of_precipitation` signal used by MET Norway and SMHI. Rain risk is therefore threshold-based from DMI precipitation intensity and is reported as `100` when the configured rain threshold is expected to be met, otherwise `0`. DMI forecast data can be rate limited when the Open Data service is busy, so Rain Radar caches responses conservatively and may show stale or unavailable forecast entities until the next successful update. |

Because of these differences, compare `sensor.<name>_rain_risk_12h` values only within the same forecast provider. MET Norway and SMHI can represent forecast probability, while DMI represents whether the configured rain threshold is expected to be met in the forecast horizon.

## Installation

Requires Home Assistant 2026.3 or newer (Python 3.14).

### HACS

Rain Radar is available as a default HACS integration:

#### Option A, My Home Assistant

Click the button below to open Rain Radar in HACS.

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Nicxe&repository=home-assistant-rain-radar&category=integration)

#### Option B, Directly in HACS

1. Open HACS in Home Assistant.
2. Search for `Rain Radar`.
3. Click Download.
4. Restart Home Assistant.

If Rain Radar does not appear in HACS yet, reload HACS or restart Home Assistant so the default repository list is refreshed.

### Manual Installation

Download `rain_radar.zip` from the latest GitHub release. Extract the archive and place the `rain_radar` folder in `config/custom_components/`, then restart Home Assistant.

## Configuration

After installation and restart, add Rain Radar to Home Assistant.

[![Open your Home Assistant instance and start configuration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start?domain=rain_radar)

You can also add it manually:

1. Go to Settings > Devices & services.
2. Click Add Integration.
3. Search for Rain Radar.
4. Follow the on-screen instructions.

| Field | Default | Notes |
| --- | --- | --- |
| Location name | `Home` | Used as the base name for the created entities. |
| Latitude | Home Assistant latitude | Must be between `-90` and `90`. |
| Longitude | Home Assistant longitude | Must be between `-180` and `180`. |
| Forecast provider | MET Norway | Used for rain arrival, rain soon, precipitation, and rain risk. Choose SMHI for Swedish point forecast data or DMI for Denmark-focused point forecast data. |
| Radar source | Nordic | Regnradar source used for radar frames and map coverage. Choose Sweden for SMHI radar frames through Regnradar or Denmark for DMI radar frames through Regnradar. |
| Rain threshold | `0.1` mm/h | Minimum intensity that counts as rain. |
| Rain soon window | `60` minutes | Look-ahead window for the rain soon binary sensor. |
| Rain risk horizon | `12` hours | Forecast horizon inspected by the rain risk sensor. |

The same values can be changed later from the integration options. Renaming a location updates its display name while retaining existing entity IDs. Duplicate checks use the current location and forecast provider, including changes made in options. The unused sampling-radius setting is hidden; previously stored values are preserved. Setup and options text is available in English, Swedish, Finnish, Norwegian Bokmål, and Danish.

## Entities

Rain Radar creates these entities for each configured location. Entity IDs use the configured location name by default, but Home Assistant may adjust them to avoid duplicates.

| Entity | Type | State | Main attributes |
| --- | --- | --- | --- |
| `binary_sensor.<name>_raining_now` | Binary sensor | `on` when current precipitation is at or above the threshold | Attribution, entry ID, stale status |
| `binary_sensor.<name>_rain_soon` | Binary sensor | `on` when rain is expected inside the configured window | Attribution, entry ID, stale status |
| `binary_sensor.<name>_radar_coverage` | Binary sensor | `on` when radar coverage is available | Attribution, entry ID, stale status |
| `sensor.<name>_precipitation_now` | Sensor | Current precipitation intensity in mm/h | Forecast samples, threshold, window, stale status |
| `sensor.<name>_rain_risk_12h` | Sensor | Highest normalized rain risk in percent | Hourly risk/probability, precipitation amount, symbol code, update status |
| `sensor.<name>_rain_arrival` | Sensor | Minutes until expected rain, when known | Attribution and entry ID |
| `sensor.<name>_data_age` | Sensor | Age of the newest available data in minutes | Attribution and entry ID |
| `sensor.<name>_provider` | Sensor | Active provider name | Provider IDs, radar source, status, forecast coverage, radar coverage, attribution |
| `sensor.<name>_latest_radar_time` | Sensor | Timestamp of the latest radar frame | Attribution and entry ID |

Raw provider payloads are not stored as entity attributes. Forecast details are bounded to the values needed by dashboards and automations. For MET Norway and SMHI, the rain risk sensor is based on provider precipitation probability where available. For DMI, it is a threshold-based forecast signal because DMI does not provide the same general precipitation probability field.

### Data quality and availability

Missing precipitation or probability is unknown, never an implicit zero. A dry forecast requires known values throughout the selected window. MET rain-risk intervals include the current, partly elapsed hour and the final overlapping hour. Data age follows the source timestamps rather than the time a cached HTTP response was received; old forecasts cannot report current rain.

MET short-term nowcast and longer-range rain risk are separate data products. If one is missing, the card still shows valid values from the other and identifies the forecast as partially available. A 120-minute rain-soon window can extend beyond the remaining nowcast coverage; unknown then means the full window cannot be assessed. When a complete window is dry, the card states that no rain arrival is expected within that window. SMHI's documented missing-value marker is treated as unknown for precipitation, probability and weather symbols.

Radar and forecasts update independently. A temporary forecast outage leaves fresh radar available, including during startup. The card reports each source's status, latest successful fetch, data age, reason and next retry when known. A valid response with missing values produces `unknown`; a failed source produces `unavailable` for its affected entities. Automation conditions should handle both states explicitly instead of treating either as dry weather.

The DMI 0/100 entity retains its threshold semantics. The card labels it as rain above the selected threshold, not meteorological probability. Hourly forecast arrival estimates are approximate. The legacy `rain_risk_12h` entity ID is retained even when the configured horizon differs; the card displays the selected horizon.

## Dashboard Card

The `rain-radar-card` is bundled with the integration. On startup, Rain Radar copies the bundled frontend assets to `config/www`, registers `/local/rain-radar-card.js?v=...` as a Lovelace JavaScript module, and exposes authenticated radar frame endpoints for the card.

After installing or updating the integration, reload your browser once if the card is not visible immediately.

Add the card through the dashboard UI editor and choose `Rain Radar Card`. The editor includes an entity selector, so select one of the Rain Radar entities for the location you want to show. `binary_sensor.<name>_rain_soon` is a good default because the card can find companion Rain Radar entities from the same integration entry.

Minimal YAML:

```yaml
type: custom:rain-radar-card
entity: binary_sensor.home_rain_soon
```

Common card options:

```yaml
type: custom:rain-radar-card
entity: binary_sensor.home_rain_soon
title: Rain risk
show_icon: true
show_status: true
show_precipitation: true
show_arrival: true
show_risk: true
show_latest_radar: true
show_provider: true
show_coverage: true
show_timeline: true
show_map: true
show_status_strip: true
show_location_marker: true
show_forecast: true
map_zoom_controls: true
map_scroll_wheel: false
forecast_minutes: 60
arrival_format: auto
height: 420
```

The card refreshes radar metadata as new frames arrive, renews expiring image links, and retries temporary failures automatically. Its timeline distinguishes observations and radar forecasts and starts at the latest observation. A radar forecast image alone does not imply a numeric rain value at your location. Times and numbers follow your Home Assistant profile; Swedish and English card text are available.

The card supports an expandable details section. Summary rows can stay visible, individual metadata rows can be enabled or disabled, and the map can be hidden when only the summary is needed.

The metadata row order can be customized with `meta_order`. Use `divider` to separate always-visible summary rows from rows that belong under the expandable details section.

```yaml
type: custom:rain-radar-card
entity: binary_sensor.home_rain_soon
meta_order:
  - status
  - arrival
  - precipitation
  - risk
  - divider
  - latest_radar
  - coverage
  - provider
  - forecast
  - timeline
  - map
```

Manual Lovelace resource setup should only be needed for troubleshooting. If you add it manually, use URL `/local/rain-radar-card.js` and type `JavaScript Module`. Do not edit Home Assistant `.storage` files directly.

## Automation Examples

Use [the automation guide](docs/automations.md) to choose between a notification
for a new rain episode and an action that can recover after a data interruption.
Check freshness and completeness on the entity used by the automation. An
unavailable or unknown value is not a dry forecast. Numeric threshold triggers
can fire again when an entity returns after an interruption.

The `rain_arrival` entity retains its numeric minutes value and now also exposes
`arrival_time` and `calculated_at`. The card anchors its estimate to these times
and follows the Home Assistant profile's local/server time-zone preference.
Hourly model estimates remain approximate.

The historical `radar_coverage` entity identifies the regional image feed;
`coverage_scope: regional_image_feed` does not prove radar coverage at your point.
Rain indicators include precipitation such as snow and mixed precipitation.
The historical entity names and IDs are retained for existing dashboards.

## Contributing

Use GitHub issues for bug reports, feature requests, and support questions. Pull requests should include relevant tests and keep user-facing text in English.

### Forecast boundaries and maintenance compatibility

Existing entity IDs, the `rain_risk_12h` key, card type and saved settings are retained.
A saved rain threshold of zero now means strictly positive precipitation. Dry
0 mm/h no longer produces a rain signal. Positive thresholds include equality
with a small tolerance for floating-point arithmetic only. Rain soon uses the
exact interval start before the end of the configured window; displayed arrival
minutes are rounded separately. These corrections may change states at boundaries.

The risk sensor exposes `covered_from` and `covered_until` in addition to the
existing `window_complete`. These describe continuous known interval coverage
containing the calculation time, stopping at a gap. They do not prove freshness;
keep checking `is_stale`. Positive partial risk remains useful, while incomplete
zero risk remains unknown. SMHI intervals use their actual duration for mm/h.

Sources, data transformations and licences are documented in the packaged
[NOTICE](custom_components/rain_radar/NOTICE.md) and linked from the radar map.
