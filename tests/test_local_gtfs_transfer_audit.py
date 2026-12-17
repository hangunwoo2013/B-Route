"""Test the read-only transfer audit on a synthetic KTDB bus-to-rail interchange."""
from __future__ import annotations

import csv
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def write_csv(zf, name, rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    zf.writestr(name, stream.getvalue())


def test_local_transfer_audit_detects_bus_rail_candidate():
    with tempfile.TemporaryDirectory(prefix="broute-transfer-audit-") as folder:
        base = Path(folder)
        database = base / "transfer.sqlite3"
        archive = base / "transfer.zip"
        files = {
            "agency.txt": [{
                "agency_id": "A1", "agency_name": "KTDB",
                "agency_url": "https://www.ktdb.go.kr/", "agency_timezone": "Asia/Seoul",
            }],
            "stops.txt": [
                {"stop_id": "A", "stop_name": "버스 출발", "stop_lat": "35.0000", "stop_lon": "129.0000"},
                {"stop_id": "X", "stop_name": "공동 환승 정류장", "stop_lat": "35.0010", "stop_lon": "129.0000"},
                {"stop_id": "D", "stop_name": "철도 도착", "stop_lat": "35.0100", "stop_lon": "129.0000"},
            ],
            "routes.txt": [
                {"route_id": "BUS", "agency_id": "A1", "route_short_name": "테스트버스",
                 "route_long_name": "버스", "route_type": "0"},
                {"route_id": "RAIL", "agency_id": "A1", "route_short_name": "테스트철도",
                 "route_long_name": "철도", "route_type": "1"},
            ],
            "trips.txt": [
                {"route_id": "BUS", "service_id": "WK", "trip_id": "TB"},
                {"route_id": "RAIL", "service_id": "WK", "trip_id": "TR"},
            ],
            "calendar.txt": [{
                "service_id": "WK", "monday": "1", "tuesday": "1", "wednesday": "1",
                "thursday": "1", "friday": "1", "saturday": "1", "sunday": "1",
                "start_date": "20170101", "end_date": "20301231",
            }],
            "stop_times.txt": [
                {"trip_id": "TB", "arrival_time": "08:50:00", "departure_time": "08:50:00",
                 "stop_id": "A", "stop_sequence": "1"},
                {"trip_id": "TB", "arrival_time": "09:00:00", "departure_time": "09:00:00",
                 "stop_id": "X", "stop_sequence": "2"},
                {"trip_id": "TR", "arrival_time": "09:05:00", "departure_time": "09:05:00",
                 "stop_id": "X", "stop_sequence": "1"},
                {"trip_id": "TR", "arrival_time": "09:20:00", "departure_time": "09:20:00",
                 "stop_id": "D", "stop_sequence": "2"},
            ],
            "transfers.txt": [{
                "from_stop_id": "X", "to_stop_id": "X",
                "transfer_type": "2", "min_transfer_time": "180",
            }],
        }
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            for name, rows in files.items():
                write_csv(zf, name, rows)

        env = os.environ.copy()
        env.update({
            "APP_ENV": "development",
            "APP_TIMEZONE": "Asia/Seoul",
            "DATA_DIR": str(base / "data"),
            "DATABASE_PATH": str(database),
        })
        env.pop("DATABASE_URL", None)
        os.environ.update({
            "APP_ENV": "development",
            "APP_TIMEZONE": "Asia/Seoul",
            "DATA_DIR": str(base / "data"),
            "DATABASE_PATH": str(database),
        })
        os.environ.pop("DATABASE_URL", None)
        api_path = ROOT / "cloud-functions" / "api" / "index.py"
        spec = importlib.util.spec_from_file_location("broute_transfer_audit_seed_api", api_path)
        assert spec and spec.loader
        api = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = api
        spec.loader.exec_module(api)
        api.init_db()
        imported = api.import_gtfs_bytes(archive.read_bytes(), archive.name)
        assert imported["routes"] == 2

        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "local_gtfs_transfer_audit.py"),
             "--db", str(database)],
            cwd=ROOT, env=env, text=True, capture_output=True, timeout=90,
        )
        assert result.returncode == 0, result.stdout + "\n" + result.stderr
        assert "버스↔철도 교차 수단 후보: 1건" in result.stdout
        assert "공동 환승 정류장" in result.stdout
