"""KTDB GTFS route_type compatibility regression (synthetic feed)."""
from __future__ import annotations

import csv
import importlib.util
import io
import os
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
tmp = Path(tempfile.mkdtemp(prefix="broute-ktdb-route-mode-"))
os.environ.update({
    "APP_ENV": "development",
    "DATA_DIR": str(tmp / "data"),
    "DATABASE_PATH": str(tmp / "data" / "test.sqlite3"),
    "APP_TIMEZONE": "Asia/Seoul",
    "APP_ORIGIN": "https://testserver",
    "GOOGLE_ADMIN_EMAIL": "owner@example.com",
    "GOOGLE_CLIENT_ID": "dummy-client",
    "SESSION_SECRET": "t" * 48,
    "DATA_GO_KR_SERVICE_KEY": "",
})
spec = importlib.util.spec_from_file_location(
    "broute_ktdb_route_mode_api", ROOT / "cloud-functions" / "api" / "index.py"
)
api = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = api
spec.loader.exec_module(api)
api.init_db()

# KTDB-specific meanings: 0/3/5 are buses; 1/4/6 are rail; 2/7
# (ferry/air) are outside the currently supported bus/rail route modes.
expected_ktdb = {
    0: "bus", 1: "rail", 2: "other", 3: "bus",
    4: "rail", 5: "bus", 6: "rail", 7: "other",
}
for route_type, expected in expected_ktdb.items():
    actual = api.classify_route_type(route_type, "KTDB")
    assert actual == expected, (route_type, expected, actual)

# Non-KTDB feeds retain standard GTFS interpretation.
assert api.classify_route_type(0, "Example Transit") == "rail"
assert api.classify_route_type(3, "Example Transit") == "bus"
assert api.classify_route_type(2, "Example Transit") == "rail"

files = {
    "agency.txt": [{
        "agency_id": "A1", "agency_name": "KTDB",
        "agency_url": "https://www.ktdb.go.kr/", "agency_timezone": "Asia/Seoul",
    }],
    "stops.txt": [
        {"stop_id": "KTDB_A", "stop_name": "출발정류장", "stop_lat": "37.0000", "stop_lon": "127.0000"},
        {"stop_id": "KTDB_B", "stop_name": "도착정류장", "stop_lat": "37.0100", "stop_lon": "127.0000"},
    ],
    "routes.txt": [{
        "route_id": "BR_TAGO_TEST_040", "agency_id": "A1",
        "route_short_name": "040", "route_long_name": "-", "route_type": "0",
    }],
    "trips.txt": [{
        "route_id": "BR_TAGO_TEST_040", "service_id": "WK", "trip_id": "KTDB_TRIP_1",
    }],
    "stop_times.txt": [
        {"trip_id": "KTDB_TRIP_1", "arrival_time": "09:00:00", "departure_time": "09:00:00",
         "stop_id": "KTDB_A", "stop_sequence": "1"},
        {"trip_id": "KTDB_TRIP_1", "arrival_time": "09:30:00", "departure_time": "09:30:00",
         "stop_id": "KTDB_B", "stop_sequence": "2"},
    ],
    "calendar.txt": [{
        "service_id": "WK", "monday": "0", "tuesday": "1", "wednesday": "0",
        "thursday": "0", "friday": "0", "saturday": "0", "sunday": "0",
        "start_date": "20261124", "end_date": "20261124",
    }],
}
buffer = io.BytesIO()
with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
    for filename, rows in files.items():
        columns = list(dict.fromkeys(key for row in rows for key in row))
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        archive.writestr(filename, output.getvalue())

validation = api.validate_gtfs_bytes(buffer.getvalue())
assert validation["valid"], validation["errors"]
imported = api.import_gtfs_bytes(buffer.getvalue(), "ktdb-route-type-test.zip")
assert imported["routes"] == 1 and imported["trips"] == 1

result = api.transit_leg(
    api.Waypoint(name="출발", lat=37.0000, lon=127.0000),
    api.Waypoint(name="도착", lat=37.0100, lon=127.0000),
    datetime.fromisoformat("2026-11-24T08:50:00+09:00"),
    80, "fast", None, mode="bus",
)
assert result is not None, "KTDB route_type=0 must be routable as a bus"
bus_steps = [step for step in result["steps"] if step.get("mode") == "bus"]
assert len(bus_steps) == 1, result
assert bus_steps[0]["route"] == "040", bus_steps[0]

print("[PASS] KTDB route_type 0-7 mapping and route_type=0 bus routing")
