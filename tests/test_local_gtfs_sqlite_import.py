"""Exercise the real streaming Worker importer against an isolated SQLite DB."""
from __future__ import annotations

import csv
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def write_csv(zf, name, columns, records):
    import io
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(records)
    zf.writestr("synthetic/" + name, stream.getvalue())


def test_local_worker_imports_into_isolated_sqlite():
    with tempfile.TemporaryDirectory(prefix="broute-local-worker-test-") as folder:
        base = Path(folder)
        archive = base / "small-feed.zip"
        database = base / "isolated.sqlite3"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            write_csv(zf, "agency.txt",
                      ["agency_id", "agency_name", "agency_url", "agency_timezone"],
                      [["A1", "KTDB", "https://www.ktdb.go.kr/", "Asia/Seoul"]])
            write_csv(zf, "stops.txt",
                      ["stop_id", "stop_name", "stop_lat", "stop_lon"],
                      [["S1", "출발", 35.15, 129.05], ["S2", "도착", 35.16, 129.06]])
            write_csv(zf, "routes.txt",
                      ["route_id", "agency_id", "route_short_name", "route_long_name", "route_type"],
                      [["R1", "A1", "1", "테스트", 0]])
            write_csv(zf, "trips.txt", ["route_id", "service_id", "trip_id"],
                      [["R1", "B1", "T1"]])
            write_csv(zf, "calendar.txt",
                      ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday",
                       "saturday", "sunday", "start_date", "end_date"],
                      [["B1", 1, 1, 1, 1, 1, 1, 1, "20250101", "20301231"]])
            write_csv(zf, "stop_times.txt",
                      ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"],
                      [["T1", "08:00:00", "08:00:00", "S1", 1],
                       ["T1", "08:10:00", "08:10:00", "S2", 2]])
            write_csv(zf, "transfers.txt",
                      ["from_stop_id", "to_stop_id", "transfer_type", "min_transfer_time"],
                      [["S1", "S2", 2, 60]])

        env = os.environ.copy()
        env.pop("DATABASE_URL", None)
        env["BROUTE_FORCE_MINIMAL_WEB_DEPS"] = "1"
        env["BROUTE_FORCE_KST_TIMEZONE_FALLBACK"] = "1"
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "local_gtfs_sqlite_import.py"),
             "--zip", str(archive), "--db", str(database)],
            cwd=ROOT, env=env, text=True, capture_output=True, timeout=90,
        )
        assert result.returncode == 0, result.stdout + "\n" + result.stderr
        assert "로컬 SQLite 가져오기 성공" in result.stdout
        assert "stop_times: 2" in result.stdout
        assert database.exists() and database.stat().st_size > 0
