# Development

Rain Radar is developed as one repository containing both the Home Assistant integration and the bundled Lovelace card.

Use Python 3.14.2 or later in the 3.14 series. Create a fresh virtual environment for the official Home Assistant test plugin. The test suite checks that the patched JSON backend is active before collecting tests.

```bash
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements_test.txt ruff==0.14.11
```

Run local validation from the repository root.

```bash
./scripts/run_ruff.sh
./scripts/run_tests.sh
node --check custom_components/rain_radar/www/rain-radar-card.js
node --test custom_components/rain_radar/tests/frontend/*.test.cjs
```

For repository-only development, install into a Home Assistant dev config:

```bash
./scripts/sync-to-ha-dev.sh
```

The script defaults to `/Volumes/config` because that is the local dev-instance path used in this workspace. Set `HA_CONFIG_DIR=/config` if your environment exposes the Home Assistant config directory there.

The card source of truth is `custom_components/rain_radar/www/rain-radar-card.js`. The integration syncs it into `config/www/rain-radar-card.js` on startup and registers the Lovelace module resource.

Do not edit Home Assistant `.storage` files directly.


For the local development workflow used here, author changes in `/Volumes/config/custom_components/rain_radar`, synchronize the bundled card immediately to `/Volumes/config/www/rain-radar-card.js`, and then copy the validated integration tree to this repository. Inspect initial differences before copying. Do not run the repository-to-HA script over newer development work.

The declared minimum is Home Assistant 2026.3.0, the first release using Python 3.14. Verify against that version in an isolated environment as well as the running development instance when changing compatibility requirements. The system Python test installation may contain an older Home Assistant version and alone does not verify this minimum.

For the December 2026 P1 maintenance verification, local tests use a separate
`.venv-p1` with Python 3.14.11, `pytest-homeassistant==2026.12.4` and
`ruff==0.14.11`. This matches HAdev Core 2026.12.4 without running older Core
versions on macOS. The repository's existing CI/test dependency pin is unchanged.
No Bluetooth override is needed for this isolated environment.


P2 adds a separate blocking `lint-and-package` CI job with Ruff 0.14.11 and an
actual ZIP/source comparison. Run `python scripts/validate-package.py` after
`./scripts/build-release-zip.sh`. It checks required notices, complete package
membership, unwanted files and every packaged file's contents. This does not
publish anything. The local `.venv-p1` still uses Core 2026.12.4, while the existing
CI dependency pin and Bluetooth override remain unchanged; local results are
not a claim that GitHub CI or the minimum supported Core has been run.

## Isolated Linux compatibility matrix

The `Core compatibility` workflow runs on pushes to `dev` that change the
workflow itself or `scripts/check-core-imports.py`. This lets us verify the
matrix before the workflow reaches the default branch. Manual dispatch is
available once the workflow is on the default branch. The three pinned Core
versions are 2026.3.0, 2026.12.4 and 2027.1.0b0. Check available release
versions before updating these pins. Results apply only to the versions tested.

The current and next-version lanes install their matching official
`pytest-homeassistant` package and run the complete integration suite. The
minimum-version lane currently verifies imports only. There is no official
`pytest-homeassistant==2026.3.0` package; the historical custom-component test
plugin changes both its import namespace and Core dependency. Do not silently
substitute Core 2026.3.1, override dependency metadata, or call the import check a
runtime test. A Linux fixture adapter and a successful full minimum-version run
remain required before closing the compatibility audit item.

`scripts/check-core-imports.py` refuses non-Linux execution. Each CI lane uses an
isolated runner, checks the exact installed Core version and runs `pip check`.
No test environment changes the running HAdev version. The tests mock provider
requests; the matrix does not need HAdev credentials or live provider access.

## Card languages and keyboard navigation

The bundled card and editor support English, Swedish, Danish, Norwegian Bokmål
(`nb`, with `no` as an alias) and Finnish. Regional language tags are accepted;
unsupported languages fall back to English. Configuration keys, selector values
and entity identifiers are language-independent.

Tab to the map to pan with arrow keys and zoom with plus/minus. The timeline
keeps its own arrow-key behavior. Map and zoom controls have translated accessible
names. Verify keyboard interaction, the accessibility tree and enlarged text in
an actual browser after changes. These checks do not substitute for testing with
VoiceOver/NVDA or the Home Assistant Companion apps.

## Radar requests and diagnostics

The public radar metadata and image clients are shared while locations are
loaded. The last unload releases both caches. Point forecasts use separate
clients. DMI's shared request manager and MET's scheduled requests keep their
existing backoff across reloads.

The API reads up to 2 MiB of decoded HTTP body for JSON and up to 24 MiB for
PNG images. Error classification uses at most 8 KiB. Radar images must stay
within 16,777,216 pixels. PNG structure and checksums are checked in an executor.
The browser decodes pixels. Provider redirects are rejected. There are at most
three simultaneous radar downloads per Home Assistant instance, independent of
forecast requests.

The `http` diagnostics show the last body size, cached body bytes, response count
and in-flight requests for each of the two radar clients and the entry's forecast
client. Each HTTP client keeps up to 256 responses and 32 MiB of decoded body
bytes. These counters exclude Python object overhead, browser memory and
separately scheduled MET requests. Use them to check for unexpected provider
changes before adjusting the limits.

### Comparing diagnostics over time

Take two diagnostics exports while the same entry is loaded. Check each HTTP
client's `since` before subtracting counts. Radar totals are shared by all
active locations. The `entry_forecast` client covers that location's direct
requests. With MET, `met_locationforecast_shared` reports the shared scheduled
client across locations and reloads. Avoid summing shared totals across exports.
DMI may also satisfy a request from its separate shared manager.

- `requests_started` counts calls to the HTTP session after admission. The
  `http_status` histogram includes conditional responses and HTTP failures.
  Timeouts before response headers have no status.
- `failed_fetches` counts failed fetch operations, including invalid data and
  queue timeouts. `retries` counts new fetch operations after an earlier failure
  for the same key. Counters do not change provider schedules.
- `cache_hits`, `shared_waits`, `backoff_hits` and `scheduled_hits` distinguish
  fresh cache reuse, concurrent consumers, suppressed retries and requests
  held by a provider's minimum interval.
- `completed_body_bytes` sums completely read JSON and image bodies before
  validation, after decompression. It excludes error text, interrupted reads,
  headers, transport overhead and map tiles requested by the browser.

The entry's `updates` section counts coordinator cycles for precipitation,
rain risk and radar, including total outages. Each cycle has one outcome per
product. An explicit incomplete window counts as partial. Stale data takes
priority over partial data. Missing window metadata is unknown. Recovery time
runs from the first observed outage to the next complete window or healthy
radar cycle, in seconds. Outside coverage ends tracking without recording a
recovery. Timing is limited by the update cadence.

Counters are in memory. An entry reload resets its cycle counts. The last
unload resets shared radar totals. A restart resets everything. Diagnostics
do not add entity attributes, Recorder rows, periodic jobs or external reports.
