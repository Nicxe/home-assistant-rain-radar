# Forecast statistics and Recorder compatibility

The December 2026 audit found a mismatch between the forecast entities' existing
`measurement` state class and Home Assistant's guidance: `measurement` describes
a present measurement, not a future prediction. Rain risk and arrival time need
a planned statistics migration. Their current public contract is retained in
this maintenance stage to avoid silently stopping existing statistics graphs.

## Observed impact

A read-only HAdev query on 31 December covered 17 December 17:38 UTC through
31 December 17:38 UTC. Precipitation, rain risk and data age each had 15 daily
statistics buckets, including partial endpoint days; arrival had 14. All four
series advertised mean statistics. This confirms existing stored series, not
that their aggregation is appropriate for forecasting.

Changing `state_class` to `None` would stop new long-term statistics for the
forecast entities. It would not rename them, change their live numeric states,
or by itself erase existing statistics. Statistics cards would cease receiving
new values. Ordinary entity cards and state-based automations would retain their
live values, but consumers that inspect `state_class` or request statistics could
change behavior. Merely retaining the entity ID does not preserve that contract.

Dashboard/config searches found no matching rain entity consumers in the
accessible HAdev definitions. The helper/config search has incomplete coverage
without the HA-MCP component, and this single dev installation says nothing
about other users' dashboards. The absence of matches is not migration approval.

## Safe next step

Prepare an explicitly documented breaking migration for the two forecast
statistics classes, with before/after statistics-card examples and a tested
replacement based on state history where suitable. Keep all existing entity
IDs, unique IDs, units, live values and quality attributes. Do not delete stored
statistics, automatically rewrite dashboards or silently create duplicate
sensors. Review precipitation's provider-dependent meaning and data-age
statistics separately instead of changing every numeric sensor together.

Recorder reported an estimated total database size of 312.12 MiB. Per-integration
usage was unavailable through the installed HA API. No reliable Rain Radar
storage-saving figure can be inferred from that total or from JSON payload size.
Measure per-entity rows and deduplicated attribute storage from a consistent,
read-only backup before excluding attributes. In particular, excluding forecast
samples could remove inputs used to reconstruct earlier forecasts even though
current states and the bundled live card remain functional. No Recorder filters,
retention, history attributes or statistics were changed during this stage.

Reference: [Home Assistant sensor state classes](https://developers.home-assistant.io/docs/core/entity/sensor/#available-state-classes).
