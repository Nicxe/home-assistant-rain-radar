# Troubleshooting

## Card Does Not Load

Restart Home Assistant and reload the browser once. Rain Radar registers `/local/rain-radar-card.js?v=...` as a JavaScript module automatically.

If the resource is missing, confirm that the integration is loaded and that `rain-radar-card.js` exists in `config/www/`.

## Sensors Work but the Map or Timeline Is Missing

The map and timeline use a location's coordinates and status across multiple
sensors. For accounts with restricted entity access, Home Assistant must allow
reading every enabled Rain Radar entity for that location. A shared dashboard or
access to one sensor alone does not grant access to the full location. Hiding
the marker only changes the display.

Check the account's intended access with the administrator. To display just the
sensor information an account can already read, set both `show_map: false` and
`show_timeline: false`. There is no need to recreate the integration or rename
entities. Do not share signed image links.

## Entities Are Unavailable

Check that the configured location is inside the selected forecast provider coverage. MET Norway and SMHI do not cover every coordinate, and Rain Radar marks unsupported locations as outside coverage when the provider reports that state.

Rain Radar marks data unavailable or stale when provider data cannot be trusted. This avoids misleading automations.

## Rate Limits Or Provider Errors

Rain Radar sends a descriptive User-Agent and uses cache headers and conditional requests where supported. If a provider returns rate limits or temporary errors, wait for the next scheduled update.

## Debug Logging

Enable debug logging for `custom_components.rain_radar` when collecting details for a GitHub issue.

Do not edit Home Assistant `.storage` files directly.

## Sharing troubleshooting information

Download integration diagnostics through Home Assistant. Rain Radar masks location,
contact and user-supplied names in that export. Do not post raw configuration,
provider request URLs, signed image URLs or dashboard exports: those may contain
coordinates, private names or temporary access credentials. HTTP errors expose only
status and a structured reason; response bodies and point URLs are not needed.

A keyless provider rejection (401/403) is retried automatically. There is no account
to reauthenticate. A different healthy source can remain available. MET
Locationforecast has an independent request gate shared between entries and reloads.
This maintenance version conservatively uses the worldwide three-hour minimum
(including Nordic locations), with a small random delay, and honours longer server
cache/backoff instructions. Nowcast remains on the existing five-minute cycle.
A tighter Nordic schedule requires a verified machine-readable model boundary;
radar image bounds are not evidence of that forecast region.

See the packaged [source and licence notice](../custom_components/rain_radar/NOTICE.md),
including the unresolved permission for Regnradar's processed images.
