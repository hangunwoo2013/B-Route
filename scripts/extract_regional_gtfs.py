#!/usr/bin/env python3
"""Extract a referentially complete Busan-area KTDB bus/rail test feed.

A trip touching the regional rectangle is kept in full, including its stops
outside the rectangle. Uses only Python's standard library and streams the
large stop_times.txt member. The rectangle is a broad test window, not an
official administrative boundary.
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_BOUNDS = (34.80, 35.55, 128.55, 129.55)  # min_lat, max_lat, min_lon, max_lon
SUPPORTED_ROUTE_TYPES = {0, 1, 3, 4, 5, 6}  # KTDB mapping: bus + rail
REQUIRED = {"agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt"}


def members_in(zf: zipfile.ZipFile) -> dict[str, str]:
    found: dict[str, str] = {}
    for info in zf.infolist():
        if info.is_dir():
            continue
        name = Path(info.filename.replace("\\", "/")).name.lower()
        if name.endswith(".txt"):
            if name in found:
                raise ValueError(f"ZIP 안에 같은 이름의 파일이 중복됨: {name}")
            found[name] = info.filename
    missing = sorted(REQUIRED - set(found))
    if missing:
        raise ValueError("필수 GTFS 파일 누락: " + ", ".join(missing))
    return found


def rows(zf: zipfile.ZipFile, member: str):
    with zf.open(member, "r") as raw:
        with io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as text:
            reader = csv.DictReader(text)
            if not reader.fieldnames:
                raise ValueError(f"CSV 헤더가 비어 있음: {member}")
            yield from reader


def headers(zf: zipfile.ZipFile, member: str) -> list[str]:
    with zf.open(member, "r") as raw:
        with io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as text:
            result = next(csv.reader(text), [])
    if not result:
        raise ValueError(f"CSV 헤더가 비어 있음: {member}")
    return result


def write_csv(zout: zipfile.ZipFile, name: str, cols: list[str], source_rows) -> int:
    count = 0
    with zout.open(name, "w") as raw:
        with io.TextIOWrapper(raw, encoding="utf-8", newline="") as text:
            writer = csv.DictWriter(text, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
            writer.writeheader()
            for row in source_rows:
                writer.writerow({key: row.get(key, "") for key in cols})
                count += 1
    return count


def extract(source: Path, destination: Path, bounds=DEFAULT_BOUNDS) -> dict[str, int]:
    min_lat, max_lat, min_lon, max_lon = bounds
    if not (-90 <= min_lat < max_lat <= 90 and -180 <= min_lon < max_lon <= 180):
        raise ValueError("좌표 범위가 올바르지 않습니다.")
    if source.resolve() == destination.resolve():
        raise ValueError("입력 ZIP과 출력 ZIP 경로가 같을 수 없습니다.")

    with zipfile.ZipFile(source, "r") as zin:
        files = members_in(zin)
        agency = list(rows(zin, files["agency.txt"]))
        names = {(r.get("agency_name") or "").strip().casefold() for r in agency}
        if not agency or names != {"ktdb"}:
            raise ValueError("이 추출기는 agency_name이 KTDB인 자료 전용입니다.")

        # A. Busan-area stops used to identify trips.
        target_stops = set()
        for r in rows(zin, files["stops.txt"]):
            sid = (r.get("stop_id") or "").strip()
            try:
                lat, lon = float(r.get("stop_lat", "")), float(r.get("stop_lon", ""))
            except (TypeError, ValueError):
                continue
            if sid and min_lat <= lat <= max_lat and min_lon <= lon <= max_lon:
                target_stops.add(sid)
        if not target_stops:
            raise ValueError("좌표 범위에서 정류장을 찾지 못했습니다.")

        # B. Keep any complete trip that calls at one or more target stops.
        candidate_trips = set()
        for r in rows(zin, files["stop_times.txt"]):
            if (r.get("stop_id") or "").strip() in target_stops:
                tid = (r.get("trip_id") or "").strip()
                if tid:
                    candidate_trips.add(tid)
        if not candidate_trips:
            raise ValueError("지역 정류장을 지나는 운행편이 없습니다.")

        candidate_routes = set()
        for r in rows(zin, files["trips.txt"]):
            if (r.get("trip_id") or "").strip() in candidate_trips:
                rid = (r.get("route_id") or "").strip()
                if rid:
                    candidate_routes.add(rid)

        selected_routes = set()
        for r in rows(zin, files["routes.txt"]):
            rid, rt = (r.get("route_id") or "").strip(), (r.get("route_type") or "").strip()
            if rid in candidate_routes and rt.isdigit() and int(rt) in SUPPORTED_ROUTE_TYPES:
                selected_routes.add(rid)
        if not selected_routes:
            raise ValueError("현재 경로 엔진이 지원하는 지역 버스·철도 노선이 없습니다.")

        selected_trips, services = set(), set()
        for r in rows(zin, files["trips.txt"]):
            tid, rid = (r.get("trip_id") or "").strip(), (r.get("route_id") or "").strip()
            if tid in candidate_trips and rid in selected_routes:
                selected_trips.add(tid)
                service = (r.get("service_id") or "").strip()
                if service:
                    services.add(service)
        if not selected_trips or not services:
            raise ValueError("선택된 노선의 운행편 또는 service_id가 없습니다.")

        # C. Spool selected stop_times to disk once, collecting every stop in
        # each selected trip. This avoids holding millions of CSV rows in RAM.
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, spool_name = tempfile.mkstemp(prefix="broute-stop-times-", suffix=".csv", dir=str(destination.parent))
        os.close(fd)
        spool = Path(spool_name)
        stop_ids, stop_time_count = set(), 0
        try:
            stop_cols = headers(zin, files["stop_times.txt"])
            with spool.open("w", encoding="utf-8", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=stop_cols, extrasaction="ignore", lineterminator="\n")
                writer.writeheader()
                for r in rows(zin, files["stop_times.txt"]):
                    if (r.get("trip_id") or "").strip() in selected_trips:
                        sid = (r.get("stop_id") or "").strip()
                        if sid:
                            stop_ids.add(sid)
                        writer.writerow({key: r.get(key, "") for key in stop_cols})
                        stop_time_count += 1
            if not stop_ids or not stop_time_count:
                raise ValueError("선택된 운행편에 정차 기록이 없습니다.")

            fd, temp_zip_name = tempfile.mkstemp(prefix="broute-regional-", suffix=".zip", dir=str(destination.parent))
            os.close(fd)
            temp_zip = Path(temp_zip_name)
            counts = {
                "target_stops_in_rectangle": len(target_stops),
                "selected_routes": len(selected_routes),
                "selected_trips": len(selected_trips),
                "selected_stops_in_full_trips": len(stop_ids),
                "selected_stop_times": stop_time_count,
            }
            try:
                with zipfile.ZipFile(temp_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as zout:
                    counts["agency.txt"] = write_csv(zout, "agency.txt", headers(zin, files["agency.txt"]), agency)
                    counts["stops.txt"] = write_csv(
                        zout, "stops.txt", headers(zin, files["stops.txt"]),
                        (r for r in rows(zin, files["stops.txt"]) if (r.get("stop_id") or "").strip() in stop_ids))
                    counts["routes.txt"] = write_csv(
                        zout, "routes.txt", headers(zin, files["routes.txt"]),
                        (r for r in rows(zin, files["routes.txt"]) if (r.get("route_id") or "").strip() in selected_routes))
                    counts["trips.txt"] = write_csv(
                        zout, "trips.txt", headers(zin, files["trips.txt"]),
                        (r for r in rows(zin, files["trips.txt"]) if (r.get("trip_id") or "").strip() in selected_trips))

                    calendar_files = [n for n in ("calendar.txt", "calendar_dates.txt") if n in files]
                    calendar_count = 0
                    for name in calendar_files:
                        calendar_count += write_csv(
                            zout, name, headers(zin, files[name]),
                            (r for r in rows(zin, files[name]) if (r.get("service_id") or "").strip() in services))
                    if not calendar_count:
                        raise ValueError("선택된 service_id의 calendar 자료가 없습니다.")
                    counts["calendar_rows"] = calendar_count

                    zout.write(spool, arcname="stop_times.txt")

                    if "transfers.txt" in files:
                        def transfer_rows():
                            for r in rows(zin, files["transfers.txt"]):
                                fs, ts = (r.get("from_stop_id") or "").strip(), (r.get("to_stop_id") or "").strip()
                                ft, tt = (r.get("from_trip_id") or "").strip(), (r.get("to_trip_id") or "").strip()
                                fr, tr = (r.get("from_route_id") or "").strip(), (r.get("to_route_id") or "").strip()
                                if fs not in stop_ids or ts not in stop_ids:
                                    continue
                                if ft and ft not in selected_trips or tt and tt not in selected_trips:
                                    continue
                                if fr and fr not in selected_routes or tr and tr not in selected_routes:
                                    continue
                                yield r
                        counts["transfers.txt"] = write_csv(
                            zout, "transfers.txt", headers(zin, files["transfers.txt"]), transfer_rows())

                os.replace(temp_zip, destination)
            finally:
                if temp_zip.exists():
                    temp_zip.unlink()

            if counts["stops.txt"] != len(stop_ids) or counts["routes.txt"] != len(selected_routes) or counts["trips.txt"] != len(selected_trips):
                raise ValueError("추출 결과의 ID 개수와 참조 대상 개수가 일치하지 않습니다.")
            counts["compressed_bytes"] = destination.stat().st_size
            return counts
        finally:
            if spool.exists():
                spool.unlink()


def main() -> int:
    p = argparse.ArgumentParser(description="KTDB GTFS 부산권 테스트 ZIP 추출")
    p.add_argument("--input", required=True, type=Path, help="원본 GTFS ZIP")
    p.add_argument("--output", required=True, type=Path, help="결과 ZIP")
    p.add_argument("--min-lat", type=float, default=DEFAULT_BOUNDS[0])
    p.add_argument("--max-lat", type=float, default=DEFAULT_BOUNDS[1])
    p.add_argument("--min-lon", type=float, default=DEFAULT_BOUNDS[2])
    p.add_argument("--max-lon", type=float, default=DEFAULT_BOUNDS[3])
    args = p.parse_args()
    if not args.input.is_file():
        print(f"입력 파일을 찾을 수 없습니다: {args.input}", file=sys.stderr)
        return 2
    try:
        result = extract(args.input, args.output, (args.min_lat, args.max_lat, args.min_lon, args.max_lon))
    except Exception as exc:
        print(f"추출 실패: {exc}", file=sys.stderr)
        return 1
    print("===== 부산권 GTFS 추출 완료 =====")
    for key, value in result.items():
        print(f"{key}: {value}")
    print(f"결과 파일: {args.output}")
    print("주의: 경로 엔진 구조 시험용이며 실제 운행일·시간표 정확성은 보증하지 않습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
