#!/usr/bin/env python3
"""Standard-library validation for a regional GTFS ZIP.

Mirrors the structural and referential checks used by workers/gtfs_import_worker.py.
It does not prove timetable freshness or real-world operational accuracy.
"""
from __future__ import annotations

import argparse
import csv
import io
import re
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path

REQUIRED = {"agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt"}
COLUMNS = {
    "agency.txt": {"agency_name", "agency_url", "agency_timezone"},
    "stops.txt": {"stop_id", "stop_name", "stop_lat", "stop_lon"},
    "routes.txt": {"route_id", "route_type"},
    "trips.txt": {"route_id", "service_id", "trip_id"},
    "stop_times.txt": {"trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"},
    "calendar.txt": {"service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "start_date", "end_date"},
    "calendar_dates.txt": {"service_id", "date", "exception_type"},
}
OPTIONAL_COLUMNS = {
    "transfers.txt": {"from_stop_id", "to_stop_id", "transfer_type"},
    "pathways.txt": {"pathway_id", "from_stop_id", "to_stop_id", "pathway_mode", "is_bidirectional"},
}
TIME_RE = re.compile(r"^\d{1,2}:[0-5]\d:[0-5]\d$")
BATCH = 5000


def fail(message: str):
    raise ValueError(message)


def file_map(zf: zipfile.ZipFile):
    files, total = {}, 0
    infos = zf.infolist()
    if len(infos) > 300:
        fail("ZIP 내부 파일이 300개를 초과합니다.")
    for info in infos:
        if info.is_dir():
            continue
        name = info.filename.replace("\\", "/")
        parts = name.split("/")
        if name.startswith("/") or any(p in ("", ".", "..") for p in parts):
            fail("안전하지 않은 ZIP 파일 경로가 있습니다.")
        if info.flag_bits & 1:
            fail("암호화된 ZIP은 지원하지 않습니다.")
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            fail("지원하지 않는 ZIP 압축 방식입니다.")
        if ((info.external_attr >> 16) & 0o170000) == 0o120000:
            fail("ZIP 심볼릭 링크는 허용하지 않습니다.")
        total += info.file_size
        if info.file_size > 3 * 1024**3 or total > 4 * 1024**3:
            fail("압축 해제 용량이 Worker 한도를 초과합니다.")
        if info.compress_size == 0 and info.file_size > 0:
            fail("비정상 압축 파일이 있습니다.")
        if info.compress_size and info.file_size / info.compress_size > 1000:
            fail("압축률이 비정상적으로 높습니다.")
        base = parts[-1].lower()
        if base.endswith(".txt"):
            if base in files:
                fail(f"중복 GTFS 파일명: {base}")
            files[base] = info.filename
    missing = sorted(REQUIRED - set(files))
    if missing:
        fail("필수 GTFS 파일 누락: " + ", ".join(missing))
    if not ({"calendar.txt", "calendar_dates.txt"} & set(files)):
        fail("calendar.txt 또는 calendar_dates.txt가 필요합니다.")
    if "frequencies.txt" in files:
        fail("frequencies.txt는 현재 경로 엔진에서 지원하지 않습니다.")
    if any(n in files for n in ("locations.geojson", "booking_rules.txt", "stop_areas.txt", "location_groups.txt")):
        fail("GTFS Flex 파일은 현재 경로 엔진에서 지원하지 않습니다.")
    return files, total


def csv_rows(zf, member):
    with zf.open(member) as raw:
        with io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames:
                fail(f"{Path(member).name}: CSV 헤더가 없습니다.")
            yield from reader


def csv_headers(zf, member):
    with zf.open(member) as raw:
        with io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as stream:
            return set(next(csv.reader(stream), []))


def insert_batches(db, sql, iterable, error):
    batch = []
    for item in iterable:
        batch.append(item)
        if len(batch) >= BATCH:
            try:
                db.executemany(sql, batch)
            except sqlite3.IntegrityError as exc:
                fail(error)
            batch.clear()
    if batch:
        try:
            db.executemany(sql, batch)
        except sqlite3.IntegrityError:
            fail(error)


def validate(path: Path):
    counts, warnings = {}, []
    with zipfile.ZipFile(path) as zf, tempfile.TemporaryDirectory(prefix="broute-gtfs-validate-") as td:
        files, total_uncompressed = file_map(zf)
        for filename, required in {**COLUMNS, **OPTIONAL_COLUMNS}.items():
            if filename in files:
                absent = sorted(required - csv_headers(zf, files[filename]))
                if absent:
                    fail(f"{filename}: 필수 열 누락: {', '.join(absent)}")

        db = sqlite3.connect(Path(td) / "check.sqlite3")
        db.execute("PRAGMA journal_mode=OFF")
        db.execute("PRAGMA synchronous=OFF")
        db.execute("PRAGMA temp_store=FILE")
        db.executescript("""
            CREATE TABLE stops(id TEXT PRIMARY KEY, parent TEXT DEFAULT '', location_type INTEGER DEFAULT 0);
            CREATE TABLE routes(id TEXT PRIMARY KEY);
            CREATE TABLE services(id TEXT PRIMARY KEY);
            CREATE TABLE trips(id TEXT PRIMARY KEY, route_id TEXT, service_id TEXT);
            CREATE TABLE stop_times(trip_id TEXT, stop_id TEXT, seq INTEGER, PRIMARY KEY(trip_id,seq));
            CREATE TABLE transfer_keys(a TEXT,b TEXT,c TEXT,d TEXT,e TEXT,f TEXT,PRIMARY KEY(a,b,c,d,e,f));
        """)
        try:
            agency = list(csv_rows(zf, files["agency.txt"]))
            if not agency:
                fail("agency.txt에 데이터가 없습니다.")
            zones = {r.get("agency_timezone", "") for r in agency if r.get("agency_timezone")}
            if zones and zones != {"Asia/Seoul"}:
                warnings.append("Asia/Seoul 이외의 시간대가 포함되어 있습니다.")
            counts["agency.txt"] = len(agency)

            bad_coords = 0
            def stop_records():
                nonlocal bad_coords
                for row in csv_rows(zf, files["stops.txt"]):
                    sid = (row.get("stop_id") or "").strip()
                    if not sid:
                        fail("stops.txt에 빈 stop_id가 있습니다.")
                    try:
                        lat, lon = float(row.get("stop_lat", "")), float(row.get("stop_lon", ""))
                        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                            bad_coords += 1
                    except (TypeError, ValueError):
                        bad_coords += 1
                    try:
                        lt = int(row.get("location_type") or 0)
                    except ValueError:
                        fail("stops.txt location_type은 정수여야 합니다.")
                    if lt not in range(5):
                        fail("stops.txt location_type은 0~4만 허용됩니다.")
                    yield (sid, (row.get("parent_station") or "").strip(), lt)
            insert_batches(db, "INSERT INTO stops VALUES(?,?,?)", stop_records(), "중복 stop_id가 있습니다.")
            if bad_coords:
                fail(f"stops.txt 좌표 오류 {bad_coords}개")
            counts["stops.txt"] = db.execute("SELECT COUNT(*) FROM stops").fetchone()[0]
            if not counts["stops.txt"]:
                fail("stops.txt에 데이터 행이 없습니다.")
            orphan = db.execute("SELECT COUNT(*) FROM stops s LEFT JOIN stops p ON p.id=s.parent WHERE s.parent<>'' AND p.id IS NULL").fetchone()[0]
            if orphan:
                fail(f"parent_station 참조 누락 {orphan}개")
            bad_parent = db.execute("""
                SELECT COUNT(*) FROM stops s JOIN stops p ON p.id=s.parent
                WHERE s.parent<>'' AND (s.location_type=1 OR
                    (s.location_type=4 AND p.location_type<>0) OR
                    (s.location_type IN (0,2,3) AND p.location_type<>1))
            """).fetchone()[0]
            if bad_parent:
                fail(f"parent_station 유형 관계 오류 {bad_parent}개")

            route_types = set()
            def route_records():
                for row in csv_rows(zf, files["routes.txt"]):
                    rid = (row.get("route_id") or "").strip()
                    raw = (row.get("route_type") or "").strip()
                    if not rid:
                        fail("routes.txt에 빈 route_id가 있습니다.")
                    if not raw.isdigit():
                        fail("routes.txt route_type이 숫자가 아닙니다.")
                    route_types.add(int(raw))
                    yield (rid,)
            insert_batches(db, "INSERT INTO routes VALUES(?)", route_records(), "중복 route_id가 있습니다.")
            counts["routes.txt"] = db.execute("SELECT COUNT(*) FROM routes").fetchone()[0]
            if not counts["routes.txt"]:
                fail("routes.txt에 데이터가 없습니다.")
            if route_types - set(range(8)):
                warnings.append("기본 route_type 외 확장 교통수단 유형이 포함되어 있습니다.")

            for filename in ("calendar.txt", "calendar_dates.txt"):
                if filename not in files:
                    continue
                def service_records():
                    for row in csv_rows(zf, files[filename]):
                        sid = (row.get("service_id") or "").strip()
                        if not sid:
                            fail(f"{filename}에 빈 service_id가 있습니다.")
                        yield (sid,)
                insert_batches(db, "INSERT OR IGNORE INTO services VALUES(?)", service_records(), "service_id 오류")
            if db.execute("SELECT COUNT(*) FROM services").fetchone()[0] == 0:
                fail("운행 서비스(service_id)가 없습니다.")
            counts["calendar.txt"] = sum(1 for _ in csv_rows(zf, files["calendar.txt"])) if "calendar.txt" in files else 0
            counts["calendar_dates.txt"] = sum(1 for _ in csv_rows(zf, files["calendar_dates.txt"])) if "calendar_dates.txt" in files else 0

            def trip_records():
                for row in csv_rows(zf, files["trips.txt"]):
                    tid = (row.get("trip_id") or "").strip()
                    rid = (row.get("route_id") or "").strip()
                    sid = (row.get("service_id") or "").strip()
                    if not tid or not rid or not sid:
                        fail("trips.txt에 필수 ID가 비어 있습니다.")
                    yield (tid, rid, sid)
            insert_batches(db, "INSERT INTO trips VALUES(?,?,?)", trip_records(), "중복 trip_id가 있습니다.")
            counts["trips.txt"] = db.execute("SELECT COUNT(*) FROM trips").fetchone()[0]
            if not counts["trips.txt"]:
                fail("trips.txt에 데이터가 없습니다.")
            missing_route = db.execute("SELECT COUNT(*) FROM trips t LEFT JOIN routes r ON r.id=t.route_id WHERE r.id IS NULL").fetchone()[0]
            missing_service = db.execute("SELECT COUNT(*) FROM trips t LEFT JOIN services s ON s.id=t.service_id WHERE s.id IS NULL").fetchone()[0]
            if missing_route or missing_service:
                fail(f"trips 참조 오류: route_id {missing_route} / service_id {missing_service}")

            bad_times = 0
            def stop_time_records():
                nonlocal bad_times
                for row in csv_rows(zf, files["stop_times.txt"]):
                    tid = (row.get("trip_id") or "").strip()
                    sid = (row.get("stop_id") or "").strip()
                    arr = (row.get("arrival_time") or "").strip()
                    dep = (row.get("departure_time") or "").strip()
                    seq_text = (row.get("stop_sequence") or "").strip()
                    if not TIME_RE.fullmatch(arr) or not TIME_RE.fullmatch(dep):
                        bad_times += 1
                    try:
                        seq = int(seq_text)
                        if seq < 0:
                            raise ValueError
                    except ValueError:
                        fail("stop_times.txt stop_sequence가 잘못되었습니다.")
                    yield (tid, sid, seq)
            insert_batches(db, "INSERT INTO stop_times VALUES(?,?,?)", stop_time_records(),
                           "중복 trip_id + stop_sequence가 있습니다.")
            if bad_times:
                fail(f"stop_times.txt 시간 형식 오류 {bad_times}개")
            counts["stop_times.txt"] = db.execute("SELECT COUNT(*) FROM stop_times").fetchone()[0]
            if not counts["stop_times.txt"]:
                fail("stop_times.txt에 데이터가 없습니다.")
            missing_trip = db.execute("SELECT COUNT(*) FROM stop_times s LEFT JOIN trips t ON t.id=s.trip_id WHERE t.id IS NULL").fetchone()[0]
            missing_stop = db.execute("SELECT COUNT(*) FROM stop_times s LEFT JOIN stops p ON p.id=s.stop_id WHERE p.id IS NULL").fetchone()[0]
            if missing_trip or missing_stop:
                fail(f"stop_times 참조 오류: trip_id {missing_trip} / stop_id {missing_stop}")

            if "transfers.txt" in files:
                transfer_count = 0
                for row in csv_rows(zf, files["transfers.txt"]):
                    transfer_count += 1
                    try:
                        typ = int(row.get("transfer_type") or 0)
                    except ValueError:
                        fail("transfers.txt transfer_type이 정수가 아닙니다.")
                    if typ not in range(6):
                        fail("transfers.txt transfer_type은 0~5만 가능합니다.")
                    fs, ts = (row.get("from_stop_id") or "").strip(), (row.get("to_stop_id") or "").strip()
                    ft, tt = (row.get("from_trip_id") or "").strip(), (row.get("to_trip_id") or "").strip()
                    fr, tr = (row.get("from_route_id") or "").strip(), (row.get("to_route_id") or "").strip()
                    if typ in (0,1,2,3) and (not fs or not ts):
                        fail("환승 유형 0~3에는 from_stop_id와 to_stop_id가 필요합니다.")
                    if typ in (4,5) and (not ft or not tt):
                        fail("환승 유형 4/5에는 from_trip_id와 to_trip_id가 필요합니다.")
                    for stop_id, label in ((fs,"from_stop_id"),(ts,"to_stop_id")):
                        if stop_id:
                            found = db.execute("SELECT location_type FROM stops WHERE id=?", (stop_id,)).fetchone()
                            if not found:
                                fail(f"transfers.txt {label}가 stops.txt에 없습니다.")
                            lt = int(found[0] or 0)
                            if typ in (4,5) and lt != 0:
                                fail(f"환승 유형 4/5의 {label}는 location_type=0이어야 합니다.")
                            if typ in (0,1,2,3) and lt not in (0,1):
                                fail(f"환승 유형 0~3의 {label}는 location_type=0 또는 1이어야 합니다.")
                    for trip_id, label in ((ft,"from_trip_id"),(tt,"to_trip_id")):
                        if trip_id and not db.execute("SELECT 1 FROM trips WHERE id=?", (trip_id,)).fetchone():
                            fail(f"transfers.txt {label}가 trips.txt에 없습니다.")
                    for route_id, label in ((fr,"from_route_id"),(tr,"to_route_id")):
                        if route_id and not db.execute("SELECT 1 FROM routes WHERE id=?", (route_id,)).fetchone():
                            fail(f"transfers.txt {label}가 routes.txt에 없습니다.")
                    if ft and fr:
                        trip_route = db.execute("SELECT route_id FROM trips WHERE id=?", (ft,)).fetchone()
                        if trip_route and trip_route[0] != fr:
                            fail("transfers.txt from_trip_id와 from_route_id가 일치하지 않습니다.")
                    if tt and tr:
                        trip_route = db.execute("SELECT route_id FROM trips WHERE id=?", (tt,)).fetchone()
                        if trip_route and trip_route[0] != tr:
                            fail("transfers.txt to_trip_id와 to_route_id가 일치하지 않습니다.")
                    key = (fs,ts,ft,tt,fr,tr)
                    try:
                        db.execute("INSERT INTO transfer_keys VALUES(?,?,?,?,?,?)", key)
                    except sqlite3.IntegrityError:
                        fail("transfers.txt 중복 규칙 키가 있습니다.")
                    if typ == 2 and not (row.get("min_transfer_time") or "").strip().isdigit():
                        fail("transfer_type=2에는 유효한 min_transfer_time이 필요합니다.")
                counts["transfers.txt"] = transfer_count
        finally:
            db.close()
    return {"valid": True, "counts": counts, "warnings": warnings,
            "uncompressed_bytes": total_uncompressed}


def main():
    parser = argparse.ArgumentParser(description="B-ROUTE Worker 규칙에 맞춘 GTFS ZIP 사전 검사")
    parser.add_argument("zip_file", type=Path)
    args = parser.parse_args()
    try:
        result = validate(args.zip_file)
    except Exception as exc:
        print(f"검증 실패: {exc}", file=sys.stderr)
        return 1
    print("===== GTFS 구조 검증 통과 =====")
    for key, value in result["counts"].items():
        print(f"{key}: {value}")
    print(f"압축 해제 크기: {result['uncompressed_bytes']:,} bytes")
    print(f"경고: {len(result['warnings'])}개")
    for warning in result["warnings"]:
        print(f"- {warning}")
    print("주의: 구조·참조 관계 검사 통과이며 실제 시간표의 정확성은 보증하지 않습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
