"""Regression test for the local route smoke test against an isolated SQLite feed."""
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


def write_csv(zf, name, records):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(records[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    zf.writestr(name, output.getvalue())


def test_local_route_smoke_test_finds_ktdb_bus():
    with tempfile.TemporaryDirectory(prefix="broute-local-route-") as folder:
        base = Path(folder)
        database = base / "route-test.sqlite3"
        archive = base / "tiny-ktdb.zip"
        files = {
            "agency.txt": [{
                "agency_id": "A1", "agency_name": "KTDB",
                "agency_url": "https://www.ktdb.go.kr/", "agency_timezone": "Asia/Seoul",
            }],
            "stops.txt": [
                {"stop_id": "A", "stop_name": "시험 출발", "stop_lat": "35.0000", "stop_lon": "129.0000"},
                {"stop_id": "M", "stop_name": "시험 중간", "stop_lat": "35.0050", "stop_lon": "129.0000"},
                {"stop_id": "D", "stop_name": "시험 도착", "stop_lat": "35.0100", "stop_lon": "129.0000"},
            ],
            "routes.txt": [{
                "route_id": "R040", "agency_id": "A1", "route_short_name": "040",
                "route_long_name": "시험 노선", "route_type": "0",
            }],
            "trips.txt": [{"route_id": "R040", "service_id": "WK", "trip_id": "T1"}],
            "calendar.txt": [{
                "service_id": "WK", "monday": "1", "tuesday": "1", "wednesday": "1",
                "thursday": "1", "friday": "1", "saturday": "1", "sunday": "1",
                "start_date": "20170101", "end_date": "20301231",
            }],
            "stop_times.txt": [
                {"trip_id": "T1", "arrival_time": "09:00:00", "departure_time": "09:00:00",
                 "stop_id": "A", "stop_sequence": "1"},
                {"trip_id": "T1", "arrival_time": "09:10:00", "departure_time": "09:10:00",
                 "stop_id": "M", "stop_sequence": "2"},
                {"trip_id": "T1", "arrival_time": "09:30:00", "departure_time": "09:30:00",
                 "stop_id": "D", "stop_sequence": "3"},
            ],
        }
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
            for name, records in files.items():
                write_csv(zf, name, records)

        env = os.environ.copy()
        env.update({
            "APP_ENV": "development",
            "APP_TIMEZONE": "Asia/Seoul",
            "DATA_DIR": str(base / "data"),
            "DATABASE_PATH": str(database),
        })
        os.environ.update({
            "APP_ENV": "development",
            "APP_TIMEZONE": "Asia/Seoul",
            "DATA_DIR": str(base / "data"),
            "DATABASE_PATH": str(database),
        })
        os.environ.pop("DATABASE_URL", None)
        env.pop("DATABASE_URL", None)
        api_path = ROOT / "cloud-functions" / "api" / "index.py"
        spec = importlib.util.spec_from_file_location("broute_local_route_seed_api", api_path)
        assert spec and spec.loader
        api = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = api
        spec.loader.exec_module(api)
        api.init_db()
        imported = api.import_gtfs_bytes(archive.read_bytes(), archive.name)
        assert imported["routes"] == 1

        result = subprocess.run(
            [
                sys.executable, str(ROOT / "scripts" / "local_gtfs_route_smoke_test.py"),
                "--db", str(database),
                "--origin-name", "시험 출발", "--origin-lat", "35.0000", "--origin-lon", "129.0000",
                "--destination-name", "시험 도착", "--destination-lat", "35.0100", "--destination-lon", "129.0000",
                "--departure", "2026-12-18T08:50:00+09:00",
                "--mode", "bus", "--max-walk-m", "200", "--horizon-hours", "8",
            ],
            cwd=ROOT, env=env, text=True, capture_output=True, timeout=90,
        )
        assert result.returncode == 0, result.stdout + "\n" + result.stderr
        assert "경로 검색 성공" in result.stdout
        assert "BUS 040" in result.stdout
        assert "09:00~09:30, 30분" in result.stdout, result.stdout
