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
