"""Validate the actual release archive against source and required notices."""

from pathlib import Path
from struct import unpack
from zipfile import ZipFile

root = Path(__file__).resolve().parents[1]
component = root / "custom_components/rain_radar"
icons = {"brand/icon.png": 256, "brand/icon@2x.png": 512}
required = {
    *icons,
    "translations/en.json",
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
    for name, size in icons.items():
        header = archive.read(name)[:24]
        if (
            len(header) != 24
            or not header.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
            or unpack(">II", header[16:]) != (size, size)
        ):
            raise SystemExit(f"Expected a {size}x{size} PNG: {name}")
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
