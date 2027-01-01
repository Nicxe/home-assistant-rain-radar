"""Exercise the offline Recorder report against a synthetic snapshot."""

from contextlib import closing
import sqlite3

import pytest

from scripts.recorder_report import report


@pytest.fixture
def snapshot(tmp_path):
    path = tmp_path / "snapshot #1.sqlite"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
        CREATE TABLE states_meta(metadata_id INTEGER PRIMARY KEY, entity_id TEXT);
        CREATE TABLE states(metadata_id INTEGER, attributes_id INTEGER);
        CREATE TABLE state_attributes(attributes_id INTEGER PRIMARY KEY, shared_attrs TEXT);
        INSERT INTO states_meta VALUES(1,'sensor.a'),(2,'sensor.b'),(3,'sensor.c');
        INSERT INTO states VALUES(1,1),(1,1),(1,2),(2,2),(2,3),(2,NULL),(3,3);
        INSERT INTO state_attributes VALUES(1,'ö'),(2,'private'),(3,'shared');
        """)
    return path


def test_counts_bytes_once_across_entities_and_repeated_rows(snapshot):
    before = snapshot.read_bytes()
    result = report(snapshot, ["sensor.a", "sensor.b", "sensor.a"])
    assert snapshot.read_bytes() == before
    assert result["entities"]["sensor.a"] == {
        "rows": 3,
        "attribute_sets": 2,
        "attribute_bytes": 9,
    }
    assert result["entities"]["sensor.b"] == {
        "rows": 3,
        "attribute_sets": 2,
        "attribute_bytes": 13,
    }
    assert result["total"] == {"rows": 6, "attribute_sets": 3, "attribute_bytes": 15}
    assert "private" not in str(result)


@pytest.mark.parametrize("suffix", ["-wal", "-shm", "-journal"])
def test_snapshot_must_be_self_contained(snapshot, suffix):
    snapshot.with_name(snapshot.name + suffix).touch()
    with pytest.raises(ValueError, match="snapshot"):
        report(snapshot, ["sensor.a"])


def test_refuse_missing_entity_or_path(snapshot):
    with pytest.raises(ValueError, match="missing"):
        report(snapshot, ["sensor.not_present"])
    absent = snapshot.with_name("absent.db")
    with pytest.raises(FileNotFoundError):
        report(absent, ["sensor.a"])
    assert not absent.exists()


def test_installed_core_recorder_tables(tmp_path):
    """Check joins and byte counts against the installed Core schema."""
    from homeassistant.components.recorder.db_schema import (
        StateAttributes,
        States,
        StatesMeta,
    )
    from sqlalchemy import create_engine

    path = tmp_path / "core.sqlite"
    engine = create_engine(f"sqlite:///{path}")
    attrs = '{"label":"Regn på väg"}'
    try:
        with engine.begin() as conn:
            for model in (StatesMeta, StateAttributes, States):
                model.__table__.create(conn)
            conn.execute(
                StatesMeta.__table__.insert(),
                {"metadata_id": 1, "entity_id": "sensor.risk"},
            )
            conn.execute(
                StateAttributes.__table__.insert(),
                {"attributes_id": 1, "shared_attrs": attrs},
            )
            conn.execute(
                States.__table__.insert(),
                [
                    {"metadata_id": 1, "attributes_id": 1, "state": state}
                    for state in ("75", "80", "unknown")
                ],
            )
    finally:
        engine.dispose()
    assert report(path, ["sensor.risk"])["total"] == {
        "rows": 3,
        "attribute_sets": 1,
        "attribute_bytes": len(attrs.encode()),
    }
