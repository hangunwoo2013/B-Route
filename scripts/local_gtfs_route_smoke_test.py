#!/usr/bin/env python3
"""Run the real B-ROUTE transit_leg search against a local SQLite GTFS feed.

This is a read-only route smoke test. It does not start the API server, change
the local database, or upload anything to a hosting provider.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace


DEFAULT_DB = "BROUTE_부산권_시험2.sqlite3"


def load_local_worker(project_root: Path, database_path: Path):
    runner_path = project_root / "scripts" / "local_gtfs_sqlite_import.py"
    spec = importlib.util.spec_from_file_location("broute_local_import_runner", runner_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"로컬 가져오기 도구를 불러오지 못했습니다: {runner_path}")
    runner = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = runner
    spec.loader.exec_module(runner)
    return runner.load_worker(project_root, database_path)


def main() -> int:
    parser = argparse.ArgumentParser(description="B-ROUTE local GTFS route smoke test")
    parser.add_argument("--db", required=True, type=Path, help="로컬 SQLite DB 경로")
    parser.add_argument("--origin-name", default="부산역")
    parser.add_argument("--origin-lat", type=float, default=35.1152)
    parser.add_argument("--origin-lon", type=float, default=129.0413)
    parser.add_argument("--destination-name", default="서면역")
    parser.add_argument("--destination-lat", type=float, default=35.1579)
    parser.add_argument("--destination-lon", type=float, default=129.0592)
    parser.add_argument("--departure", default="2026-12-18T08:00:00+09:00",
                        help="ISO 8601 출발시각 (기본값: 2026-12-18 08:00 KST)")
    parser.add_argument("--mode", choices=("bus", "rail", "transit"), default="transit")
    parser.add_argument("--max-walk-m", type=int, default=1800)
    parser.add_argument("--horizon-hours", type=float, default=8.0,
                        help="이번 시험의 검색 시간 범위(1~36시간, 기본 8시간)")
    args = parser.parse_args()

    db_path = args.db.expanduser().resolve()
    project_root = Path(__file__).resolve().parents[1]
    if not db_path.is_file():
        print(f"SQLite DB 파일이 없습니다: {db_path}", file=sys.stderr)
        return 2
    if not 1 <= args.horizon_hours <= 36:
        print("--horizon-hours는 1~36 사이여야 합니다.", file=sys.stderr)
        return 2
    if not 200 <= args.max_walk_m <= 5000:
        print("--max-walk-m은 200~5000 사이여야 합니다.", file=sys.stderr)
        return 2

    try:
        worker = load_local_worker(project_root, db_path)
        api = worker.api
        with closing(api.db()) as con:
            active = con.execute(
                "SELECT feed_id,agency FROM feeds WHERE is_active=1 ORDER BY imported_at DESC"
            ).fetchall()
            if not active:
                raise RuntimeError("활성 GTFS Feed가 없습니다.")
            print("===== 활성 GTFS Feed =====")
            for row in active:
                print(f"- {row['agency']} / {row['feed_id']}")

        try:
            depart = datetime.fromisoformat(args.departure)
        except ValueError as exc:
            raise ValueError("--departure는 ISO 8601 날짜·시간이어야 합니다.") from exc
        if depart.tzinfo is None:
            depart = depart.replace(tzinfo=api.TZ)
        depart = depart.astimezone(api.TZ)

        origin = SimpleNamespace(name=args.origin_name, lat=args.origin_lat, lon=args.origin_lon)
        destination = SimpleNamespace(name=args.destination_name, lat=args.destination_lat, lon=args.destination_lon)

        start_stops = api.nearest_gtfs_stops(origin.lat, origin.lon, args.max_walk_m, limit=8)
        end_stops = api.nearest_gtfs_stops(destination.lat, destination.lon, args.max_walk_m, limit=8)
        print("\n===== 출발지 주변 GTFS 정류장 =====")
        for stop in start_stops:
            print(f"- {stop['name']} / {stop['distance_m']:.0f}m / {stop['stop_id']}")
        print("\n===== 도착지 주변 GTFS 정류장 =====")
        for stop in end_stops:
            print(f"- {stop['name']} / {stop['distance_m']:.0f}m / {stop['stop_id']}")
        if not start_stops or not end_stops:
            print("\n출발지 또는 도착지 주변에서 GTFS 정류장을 찾지 못했습니다.")
            print("좌표를 조정하거나 --max-walk-m 값을 늘려 다시 시험하세요.")
            return 3

        # transit_leg currently requests 36 hours. For a safe first test on a
        # phone, clamp only this invocation to the requested shorter horizon.
        original_builder = api.build_connections
        horizon_seconds = int(args.horizon_hours * 3600)

        def bounded_builder(service_date, after_ts, before_ts):
            return original_builder(
                service_date, after_ts, min(before_ts, after_ts + horizon_seconds)
            )

        api.build_connections = bounded_builder
        print("\n===== 경로 계산 =====")
        print(f"출발: {origin.name} ({origin.lat}, {origin.lon})")
        print(f"도착: {destination.name} ({destination.lat}, {destination.lon})")
        print(f"출발 시각: {depart.isoformat()}")
        print(f"교통수단: {args.mode} / 최대 도보: {args.max_walk_m}m")
        print(f"검색 범위: {args.horizon_hours:g}시간")

        result = api.transit_leg(
            origin, destination, depart, args.max_walk_m, "fast", None, mode=args.mode
        )
        if result is None:
            print("\n===== 경로 검색 결과: 경로 없음 =====")
            print("이 결과만으로 데이터 오류라고 단정할 수 없습니다.")
            print("정류장 위치, 해당 시간대 운행편, 환승 연결 조건을 추가 점검해야 합니다.")
            return 4

        print("\n===== 경로 검색 성공 =====")
        print(f"도착 시각: {result['arrival']}")
        print(f"탑승 시간: {result['ride_minutes']}분")
        print(f"도보 시간: {result['walk_minutes']}분")
        print(f"대기 시간: {result['wait_minutes']}분")
        print(f"환승 횟수: {result['transfers']}회")
        print(f"노선: {', '.join(result['lines']) or '(표시할 노선명 없음)'}")
        print("\n===== 상세 단계 =====")
        for index, step in enumerate(result["steps"], 1):
            mode = step.get("mode", "unknown")
            if mode in ("bus", "rail"):
                print(
                    f"{index}. {mode.upper()} {step.get('route', '')}: "
                    f"{step.get('from', '')} → {step.get('to', '')} "
                    f"({step.get('departure_time', '')}~{step.get('arrival_time', '')}, "
                    f"{step.get('minutes', 0)}분)"
                )
            elif mode == "walk":
                print(
                    f"{index}. 도보: {step.get('from', '')} → {step.get('to', '')} "
                    f"({step.get('minutes', 0)}분)"
                )
            else:
                print(f"{index}. {json.dumps(step, ensure_ascii=False)}")

        print("\n주의: 이 시험은 경로 엔진 작동 여부만 확인합니다.")
        print("사용한 KTDB 자료는 2025년 기준 참고용이며 실제 현재 운행시간표를 보장하지 않습니다.")
        print("로컬 SQLite DB는 변경하거나 운영 서버로 전송하지 않았습니다.")
        return 0
    except Exception as exc:
        print(f"경로 시험 실패: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
