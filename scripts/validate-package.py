"""Validate the actual release archive against source and required notices."""

from pathlib import Path
from zipfile import ZipFile

root = Path(__file__).resolve().parents[1]
component = root / "custom_components/rain_radar"
required = {
    "manifest.json",
    "LICENSE",
    "NOTICE.md",
    "www/rain-radar-card.js",
    "www/sources.html",
    "www/vendor/leaflet/LICENSE",
}
with ZipFile(component.with_suffix(".zip")) as archive:
    files = {name for name in archive.namelist() if not name.endswith("/")}
    if not required <= files:
        raise SystemExit(f"Required package files missing: {sorted(required - files)}")
    expected = {
        path.relative_to(component).as_posix()
        for path in component.rglob("*")
        if path.is_file()
        and "tests" not in path.relative_to(component).parts
        and "__pycache__" not in path.parts
        and path.suffix != ".pyc"
        and path.name != ".DS_Store"
    }
    if files != expected:
        raise SystemExit(f"Package/source file mismatch: {sorted(files ^ expected)}")
    for name in sorted(files):
        if archive.read(name) != (component / name).read_bytes():
            raise SystemExit(f"Package content differs: {name}")
