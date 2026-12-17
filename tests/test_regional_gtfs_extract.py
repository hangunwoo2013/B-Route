"""Tests for the streaming KTDB regional GTFS extractor."""
from __future__ import annotations

import csv
import importlib.util
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "extract_regional_gtfs.py"
spec = importlib.util.spec_from_file_location("regional_gtfs_extractor", SCRIPT)
extractor = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(extractor)

VALIDATOR_SCRIPT = ROOT / "scripts" / "validate_regional_gtfs.py"
validator_spec = importlib.util.spec_from_file_location("regional_gtfs_validator", VALIDATOR_SCRIPT)
validator = importlib.util.module_from_spec(validator_spec)
assert validator_spec and validator_spec.loader
validator_spec.loader.exec_module(validator)


def add_csv(zf, name, header, records):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(records)
    zf.writestr("202503_GTFS_DataSet/" + name, stream.getvalue())


class RegionalGtfsExtractTest(unittest.TestCase):
    def test_keeps_entire_trip_and_only_supported_modes(self):
        with tempfile.TemporaryDirectory() as folder:
            source, output = Path(folder) / "source.zip", Path(folder) / "busan.zip"
            with zipfile.ZipFile(source, "w", zipfile.ZIP_DEFLATED) as zf:
                add_csv(zf, "agency.txt",
                        ["agency_id", "agency_name", "agency_url", "agency_timezone"],
                        [["A1", "KTDB", "https://www.ktdb.go.kr/", "Asia/Seoul"]])
                add_csv(zf, "stops.txt", ["stop_id", "stop_name", "stop_lat", "stop_lon"], [
                    ["OUT1", "outside origin", "36.000", "128.000"],
                    ["IN1", "regional stop", "35.100", "129.000"],
                    ["OUT2", "outside destination", "36.100", "128.100"],
                    ["OTHER", "unrelated", "37.000", "127.000"],
                ])
                add_csv(zf, "routes.txt",
                        ["route_id", "agency_id", "route_short_name", "route_long_name", "route_type"], [
                    ["BUS", "A1", "1", "Bus", "0"], ["FERRY", "A1", "F1", "Ferry", "2"]])
                add_csv(zf, "trips.txt", ["route_id", "service_id", "trip_id"], [
                    ["BUS", "SV1", "T_BUS"], ["FERRY", "SV2", "T_FERRY"], ["BUS", "SV3", "T_OTHER"]])
                add_csv(zf, "calendar.txt",
                        ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday",
                         "saturday", "sunday", "start_date", "end_date"], [
                    ["SV1", 1, 1, 1, 1, 1, 1, 1, "20250101", "20301231"],
                    ["SV2", 1, 1, 1, 1, 1, 1, 1, "20250101", "20301231"],
                    ["SV3", 1, 1, 1, 1, 1, 1, 1, "20250101", "20301231"]])
                add_csv(zf, "stop_times.txt",
                        ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"], [
                    ["T_BUS", "08:00:00", "08:00:00", "OUT1", 1],
                    ["T_BUS", "08:20:00", "08:20:00", "IN1", 2],
                    ["T_BUS", "08:40:00", "08:40:00", "OUT2", 3],
                    ["T_FERRY", "09:00:00", "09:00:00", "IN1", 1],
                    ["T_OTHER", "10:00:00", "10:00:00", "OTHER", 1]])
                add_csv(zf, "transfers.txt",
                        ["from_stop_id", "to_stop_id", "transfer_type", "min_transfer_time"], [
                    ["OUT1", "IN1", 2, 120], ["OTHER", "IN1", 2, 100]])

            counts = extractor.extract(source, output)
            validation = validator.validate(output)
            self.assertTrue(validation["valid"])
            self.assertEqual(validation["counts"]["stop_times.txt"], 3)
            self.assertEqual(counts["selected_trips"], 1)
            self.assertEqual(counts["selected_routes"], 1)
            self.assertEqual(counts["selected_stops_in_full_trips"], 3)
            self.assertEqual(counts["selected_stop_times"], 3)
            with zipfile.ZipFile(output) as zf:
                def read(name):
                    return list(csv.DictReader(io.TextIOWrapper(
                        zf.open(name), encoding="utf-8-sig", newline="")))
                self.assertEqual({r["stop_id"] for r in read("stops.txt")}, {"OUT1", "IN1", "OUT2"})
                self.assertEqual({r["trip_id"] for r in read("trips.txt")}, {"T_BUS"})
                self.assertEqual(len(read("stop_times.txt")), 3)
                self.assertEqual(len(read("transfers.txt")), 1)
                self.assertEqual({r["service_id"] for r in read("calendar.txt")}, {"SV1"})


if __name__ == "__main__":
    unittest.main()
