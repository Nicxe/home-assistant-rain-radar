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

## Check Recorder usage before changing history

Start with a fresh Recorder database usage report on versions that support it.
An empty cached report can mean that usage has not been calculated yet. Match
the current entity IDs and statistics IDs individually. A truncated report can
omit smaller series and renamed entities may have older IDs.

On 1 January 2027, a fresh report on Home Assistant Core 2026.12.4 included all
nine current entities and four statistics series for one test location. It
counted 27,135 retained states, 14,363 long-term statistics rows and 11,156
short-term rows. Recorder attributed about 43 MiB to state attributes. Current
precipitation and 12-hour rain risk together accounted for 51% of that estimate.
This is one installation's retained history across multiple versions.

Recorder estimates each entity's share of table storage. Shared attributes are
apportioned across references. These figures cannot predict reclaimable space.
Use a consistent offline snapshot for distinct attribute payload sizes. Excluding
forecast samples could remove the data needed to reconstruct earlier forecasts.
This stage keeps all filters, retention, history attributes and statistics intact.

Reference: [Home Assistant sensor state classes](https://developers.home-assistant.io/docs/core/entity/sensor/#available-state-classes).

## Compare a graph before migrating

Preview the two cards side by side in a temporary view. Use the existing
entity ID, and repeat with the arrival sensor. Both examples work with
the current integration. No statistics migration has been applied.

```yaml
type: horizontal-stack
cards:
  - type: statistics-graph
    entities:
      - sensor.home_rain_risk_12h
    days_to_show: 1
    period: hour
    stat_types: [mean]
    chart_type: line
  - type: history-graph
    entities:
      - sensor.home_rain_risk_12h
    hours_to_show: 24
```

The left card shows hourly means. The right card shows recorded states within
the detailed history retention window. HAdev rendered both on 1 January 2027.
An hourly mean can hide peaks and the time of a threshold crossing. State
history can include gaps during interruptions. It cannot replace long-term
aggregates after detailed states expire. Keep the existing graph if a user
depends on hourly statistics. A future migration needs a separate release
decision, a verified history window and a plan for consumers of long-term data.

## Measure a standalone SQLite snapshot

Use a verified, complete SQLite backup of a Home Assistant Recorder database
with the modern shared-attribute schema. Work on a private, detached local copy.
Do not pass a running database, a network mount or a lone copy of a live WAL
database. SQLite's immutable mode assumes the file will never change. The tool
rejects sidecar files and checks integrity, but cannot detect missing unmerged
transactions from a copied main file. Never delete sidecars to make a copy pass.

Run from the repository root with the actual entity IDs, including renamed ones.

```sh
python scripts/recorder_report.py /path/to/offline-snapshot.sqlite \
  sensor.home_rain_risk_12h sensor.home_rain_arrival
```

The report covers all retained state rows for the selected IDs and counts the
bytes in each distinct shared attribute record once. The combined total also
deduplicates across the selected IDs. Other entities may reference the same
records, so these numbers cannot predict reclaimable disk space. They exclude
legacy inline attributes, database overhead, indexes and statistics tables.
Keep the output private because it contains the supplied entity IDs.
