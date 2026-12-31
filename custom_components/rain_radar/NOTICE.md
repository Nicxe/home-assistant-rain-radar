# Sources, licences and transformations

Rain Radar is independent software. No weather or map provider endorses it.

- Rain Radar code: MIT; see `LICENSE`.
- Leaflet 1.9.4: BSD-2-Clause, copyright Volodymyr Agafonkin and CloudMade;
  the unchanged licence is in `www/vendor/leaflet/LICENSE`.
  Source: https://github.com/Leaflet/Leaflet/tree/v1.9.4
- MET Norway forecast data: https://api.met.no/ — CC BY 4.0 / NLOD 2.0.
  Policy: https://docs.api.met.no/doc/License
- SMHI SNOW forecast data: https://opendata.smhi.se/metfcst/snow1gv1/ —
  Creative Commons Attribution 4.0.
  Policy: https://www.smhi.se/data/om-smhis-data/villkor-for-anvandning
- Danish Meteorological Institute (DMI) forecast data:
  https://opendataapi.dmi.dk/ — Creative Commons Attribution 4.0.
  Policy: https://www.dmi.dk/friedata/dokumentation/terms-of-use
- CC BY 4.0 licence: https://creativecommons.org/licenses/by/4.0/
- Default map: © OpenStreetMap contributors, ODbL.
  https://www.openstreetmap.org/copyright
  Tile usage policy: https://operations.osmfoundation.org/policies/tiles/
  A custom tile source retains its own attribution and terms.

Rain Radar selects a geographic point and time window, converts interval
precipitation amounts to mean mm/h, derives rain threshold indicators and
arrival estimates, and summarizes the maximum available interval probability.
DMI risk is a threshold indicator (0/100), not a meteorological probability.
Missing data is kept unknown. Radar images are projected and their opacity
and colour masks are processed for display. These are Rain Radar transformations,
not unmodified provider products.

## Regnradar imagery: permission remains unverified

Regional images are retrieved from https://api.regnradar.se/ and credited to
Regnradar/Vackertväder (https://regnradar.se/), with underlying MET Norway,
SMHI or DMI data. The open-data licences above do not establish permission
for redistribution or transformation of Regnradar's processed images.
As of 2026-12-31, no explicit third-party licence for those images has been
verified. Before public distribution, the maintainer must document the applicable
permission or decide on a separately planned source replacement. Existing provider
choices and saved dashboards are preserved during this local maintenance work.
No claim that these processed images are covered by the project's MIT licence
or the underlying data licence is made.
