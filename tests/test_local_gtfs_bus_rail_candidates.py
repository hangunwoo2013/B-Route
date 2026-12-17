"""Tests for the read-only nearby bus/rail candidate audit."""
from __future__ import annotations

import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def make_database(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript("""
      CREATE TABLE feeds (
        feed_id TEXT PRIMARY KEY, agency TEXT NOT NULL, is_active INTEGER NOT NULL
      );
      CREATE TABLE stops (
        feed_id TEXT NOT NULL, stop_id TEXT NOT NULL, name TEXT, lat REAL NOT NULL,
        lon REAL NOT NULL, location_type INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(feed_id, stop_id)
      );
      CREATE TABLE routes (
        feed_id TEXT NOT NULL, route_id TEXT NOT NULL, short_name TEXT,
        long_name TEXT, route_type INTEGER, PRIMARY KEY(feed_id, route_id)
      );
      CREATE TABLE trips (
        feed_id TEXT NOT NULL, trip_id TEXT NOT NULL, route_id TEXT NOT NULL,
        PRIMARY KEY(feed_id, trip_id)
      );
      CREATE TABLE stop_times (
        feed_id TEXT NOT NULL, trip_id TEXT NOT NULL, stop_id TEXT NOT NULL,
        PRIMARY KEY(feed_id, trip_id, stop_id)
      );
    """)
    con.execute("INSERT INTO feeds VALUES('F1','KTDB',1)")
    con.executemany(
        "INSERT INTO stops(feed_id,stop_id,name,lat,lon,location_type) VALUES(?,?,?,?,?,0)",
        [
            ("F1", "BUS1", "서면역 버스정류장", 35.1579, 129.0597),
            ("F1", "RAIL1", "서면", 35.1579, 129.0592),
        ],
    )
    con.executemany(
        "INSERT INTO routes(feed_id,route_id,short_name,long_name,route_type) VALUES(?,?,?,?,?)",
        [
            ("F1", "B1", "1004", "버스 1004", 0),
            ("F1", "R1", "부산2호선", "부산2호선", 1),
        ],
    )
    con.executemany(
        "INSERT INTO trips(feed_id,trip_id,route_id) VALUES(?,?,?)",
        [("F1", "TB1", "B1"), ("F1", "TR1", "R1")],
    )
    con.executemany(
        "INSERT INTO stop_times(feed_id,trip_id,stop_id) VALUES(?,?,?)",
        [("F1", "TB1", "BUS1"), ("F1", "TR1", "RAIL1")],
    )
    con.commit()
    con.close()


def test_nearby_bus_rail_candidate_audit_is_read_only():
    import tempfile

    with tempfile.TemporaryDirectory(prefix="broute-nearby-audit-") as folder:
        db = Path(folder) / "candidate.sqlite3"
        make_database(db)
        before = db.read_bytes()
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "local_gtfs_bus_rail_candidates.py"),
                "--db", str(db),
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=30,
        )
        assert result.returncode == 0, result.stdout + "\n" + result.stderr
        assert "버스 정류장: 1개 / 철도 정류장: 1개" in result.stdout
        assert "[철도] 서면 [RAIL1]" in result.stdout
        assert "[버스] 서면역 버스정류장 [BUS1]" in result.stdout
        assert "이름 일치" in result.stdout
        assert db.read_bytes() == before
