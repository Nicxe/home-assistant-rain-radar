"""Count stored states and distinct attribute payloads in an offline HA snapshot."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys


def report(snapshot: Path, entity_ids: list[str]) -> dict:
    """Aggregate only selected IDs. Never fetch the attribute contents into Python."""
    path = snapshot.resolve(strict=True)
    if path.is_relative_to("/Volumes") or path.is_relative_to("/config"):
        raise ValueError(
            "Use a local offline snapshot outside HA configuration or mounted shares"
        )
    if any(
        path.with_name(path.name + suffix).exists()
        for suffix in ("-wal", "-shm", "-journal")
    ):
        raise ValueError("Use a standalone snapshot without WAL, SHM or journal files")
    ids = sorted(set(entity_ids))
    if not ids:
        raise ValueError("Specify the Rain Radar entity IDs")
    entities = {}
    all_sizes = {}
    with closing(
        sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
            raise ValueError("The snapshot failed SQLite quick_check")
        for entity in ids:
            row = db.execute(
                "SELECT metadata_id FROM states_meta WHERE entity_id=?", (entity,)
            ).fetchone()
            if row is None:
                raise ValueError(f"Entity missing from snapshot: {entity}")
            rows = size = sets = 0
            for key, count, length in db.execute(
                """
                SELECT s.attributes_id, count(*), length(CAST(a.shared_attrs AS BLOB))
                FROM states s LEFT JOIN state_attributes a ON s.attributes_id=a.attributes_id
                WHERE s.metadata_id=? GROUP BY s.attributes_id
                """,
                row,
            ):
                rows += count
                if key is not None:
                    if length is None:
                        raise ValueError("Missing shared attributes in snapshot")
                    sets += 1
                    size += length
                    all_sizes[key] = length
            entities[entity] = {
                "rows": rows,
                "attribute_sets": sets,
                "attribute_bytes": size,
            }
    return {
        "entities": entities,
        "total": {
            "rows": sum(e["rows"] for e in entities.values()),
            "attribute_sets": len(all_sizes),
            "attribute_bytes": sum(all_sizes.values()),
        },
    }


def main() -> None:
    """Print counts without raw states, names from attributes or coordinates."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("entity_ids", nargs="+")
    args = parser.parse_args()
    try:
        result = report(args.snapshot, args.entity_ids)
    except (OSError, sqlite3.Error, ValueError) as err:
        parser.error(str(err))
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
