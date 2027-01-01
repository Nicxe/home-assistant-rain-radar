"""Check import compatibility in an isolated Linux Home Assistant environment."""

from importlib import import_module, metadata
from pathlib import Path
import sys

# This gate deliberately never launches a different Core on the developer's Mac.
if sys.platform != "linux":
    sys.exit("Run this compatibility check only in an isolated Linux environment")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
COMPONENT = ROOT / "custom_components" / "rain_radar"

for source in sorted(COMPONENT.rglob("*.py")):
    if "tests" in source.relative_to(COMPONENT).parts:
        continue
    parts = source.relative_to(ROOT).with_suffix("").parts
    module = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
    import_module(module)

sys.stdout.write(
    f"Integration imports passed on Core {metadata.version('homeassistant')}\n"
)
