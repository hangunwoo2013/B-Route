#!/usr/bin/env python3
"""Read-only audit of GTFS transfer rules and the bus/rail modes at each endpoint."""
from __future__ import annotations

import argparse
import math
import sqlite3
import sys
from pathlib import Path


def route_mode(route_type, agency):
    try:
        value = int(route_type if route_type not in (None, "") else 3)
    except (TypeError, ValueError):
        value = 3
    if str(agency or "").strip().casefold() == "ktdb":
        if value in (0, 3, 5):
            return "bus"
        if value in (1, 4, 6):
            return "rail"
        return "other"
    if value == 3 or 200 <= value < 300 or 700 <= value < 900:
        return "bus"
    if value in (0, 1, 2, 5, 6, 7) or 100 <= value < 200 or 400 <= value < 500 or 900 <= value < 1000:
        return "rail"
    return "other"


def distance_m(a, b):
    radius = 6371000.0
    lat1, lon1 = math.radians(a["lat"]), math.radians(a["lon"])
    lat2, lon2 = math.radians(b["lat"]), math.radians(b["lon"])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(h)))


def main():
    parser = argparse.ArgumentParser(description="B-ROUTE local GTFS transfer audit (read-only)")
    parser.add_argument("--db", required=True, type=Path, help="로컬 SQLite DB")
    args = parser.parse_args()
    path = args.db.expanduser().resolve()
    if not path.is_file():
        print(f"DB 파일이 없습니다: {path}", file=sys.stderr)
        return 2

    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=30000")
    try:
        transfers = con.execute(
            "SELECT x.*,a.name AS from_name,a.lat AS from_lat,a.lon AS from_lon,a.parent_station AS from_parent,"
            "b.name AS to_name,b.lat AS to_lat,b.lon AS to_lon,b.parent_station AS to_parent "
            "FROM gtfs_transfers x "
            "JOIN stops a ON a.feed_id=x.feed_id AND a.stop_id=x.from_stop_id "
            "JOIN stops b ON b.feed_id=x.feed_id AND b.stop_id=x.to_stop_id "
            "JOIN feeds f ON f.feed_id=x.feed_id AND f.is_active=1 "
            "ORDER BY x.feed_id,x.from_stop_id,x.to_stop_id"
        ).fetchall()
        print("===== 활성 Feed의 GTFS 환승 규칙 =====")
        print(f"활성 환승 규칙: {len(transfers)}건")
        if not transfers:
            print("활성 Feed에서 환승 규칙을 찾지 못했습니다.")
            return 0

        mode_cache = {}

        def modes_at(feed_id, stop_id):
            key = (feed_id, stop_id)
            if key in mode_cache:
                return mode_cache[key]
            rows = con.execute(
                "SELECT DISTINCT r.route_id,COALESCE(r.short_name,r.long_name,r.route_id) AS route_name,"
                "r.route_type,f.agency "
                "FROM stop_times st "
                "JOIN trips t ON t.feed_id=st.feed_id AND t.trip_id=st.trip_id "
                "JOIN routes r ON r.feed_id=t.feed_id AND r.route_id=t.route_id "
                "JOIN feeds f ON f.feed_id=st.feed_id "
                "WHERE st.feed_id=? AND st.stop_id=? ORDER BY route_name",
                (feed_id, stop_id),
            ).fetchall()
            items = []
            for row in rows:
                items.append({
                    "route_id": row["route_id"],
                    "route": row["route_name"],
                    "mode": route_mode(row["route_type"], row["agency"]),
                })
            mode_cache[key] = items
            return items

        cross_count = 0
        for index, row in enumerate(transfers, 1):
            from_routes = modes_at(row["feed_id"], row["from_stop_id"])
            to_routes = modes_at(row["feed_id"], row["to_stop_id"])
            from_modes = sorted({x["mode"] for x in from_routes if x["mode"] in ("bus", "rail")})
            to_modes = sorted({x["mode"] for x in to_routes if x["mode"] in ("bus", "rail")})
            from_parent = (row["from_parent"] or "").strip()
            to_parent = (row["to_parent"] or "").strip()
            same_parent = bool(from_parent and from_parent == to_parent)
            a = {"lat": row["from_lat"], "lon": row["from_lon"]}
            b = {"lat": row["to_lat"], "lon": row["to_lon"]}
            metres = distance_m(a, b)
            cross = ("bus" in from_modes and "rail" in to_modes) or ("rail" in from_modes and "bus" in to_modes)
            if cross:
                cross_count += 1
            print(f"\n[{index}] transfer_type={row['transfer_type']} / 최소 환승시간={row['min_transfer_time'] or 0}초")
            print(f"  출발: {row['from_name']} [{row['from_stop_id']}]")
            print(f"    수단: {', '.join(from_modes) or '확인할 운행 노선 없음'}")
            print(f"    노선: {', '.join(dict.fromkeys(x['route'] for x in from_routes[:8])) or '-'}")
            print(f"  도착: {row['to_name']} [{row['to_stop_id']}]")
            print(f"    수단: {', '.join(to_modes) or '확인할 운행 노선 없음'}")
            print(f"    노선: {', '.join(dict.fromkeys(x['route'] for x in to_routes[:8])) or '-'}")
            print(f"  연결: 동일 정류장 ID={row['from_stop_id'] == row['to_stop_id']} / "
                  f"동일 상위역={same_parent} / 좌표 거리={metres:.0f}m")
            if row["from_trip_id"] or row["to_trip_id"] or row["from_route_id"] or row["to_route_id"]:
                print("  제한 조건: "
                      f"from_trip={row['from_trip_id'] or '-'}, to_trip={row['to_trip_id'] or '-'}, "
                      f"from_route={row['from_route_id'] or '-'}, to_route={row['to_route_id'] or '-'}")
            if cross:
                print("  판정: 버스↔철도 교차 수단 후보")
            else:
                print("  판정: 현재 정류장별 운행 노선 기준 교차 수단 연결 미확인")

        print("\n===== 요약 =====")
        print(f"환승 규칙 전체: {len(transfers)}건")
        print(f"버스↔철도 교차 수단 후보: {cross_count}건")
        print("주의: 후보는 정류장별 노선 유형을 기준으로 한 구조 점검입니다. 실제 경로 가능 여부는 날짜·시간·방향·환승 연결을 추가로 계산해야 합니다.")
        print("이 검사는 읽기 전용이며 SQLite DB를 수정하지 않았습니다.")
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    raise SystemExit(main())
