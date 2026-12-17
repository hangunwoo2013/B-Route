#!/usr/bin/env python3
"""Read-only audit of nearby bus stops around rail stops in active GTFS feeds.

Nearby pairs are candidates for manual review only. This tool never creates
walking links and never modifies the SQLite database.
"""
from __future__ import annotations

import argparse
import math
import re
import sqlite3
import sys
import unicodedata
from collections import defaultdict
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


def haversine_m(a_lat, a_lon, b_lat, b_lon):
    radius = 6371000.0
    lat1, lon1 = math.radians(a_lat), math.radians(a_lon)
    lat2, lon2 = math.radians(b_lat), math.radians(b_lon)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(h)))


def normalized_name(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    value = re.sub(r"[\W_]+", "", value, flags=re.UNICODE)
    for suffix in ("버스정류장", "정류장", "도시철도", "지하철", "역"):
        if value.endswith(suffix) and len(value) > len(suffix):
            value = value[:-len(suffix)]
    return value


def name_match(a, b):
    left, right = normalized_name(a), normalized_name(b)
    if not left or not right:
        return ""
    if left == right:
        return "이름 일치"
    shorter, longer = sorted((left, right), key=len)
    if len(shorter) >= 2 and shorter in longer:
        return "이름 일부 일치"
    return ""


def load_nodes(con):
    """Return active-feed stop nodes with the route modes serving each stop."""
    nodes = {}
    sql = """
      SELECT DISTINCT st.feed_id, st.stop_id, s.name, s.lat, s.lon,
             r.route_id, r.short_name, r.long_name, r.route_type, f.agency
      FROM stop_times st
      JOIN trips t ON t.feed_id=st.feed_id AND t.trip_id=st.trip_id
      JOIN routes r ON r.feed_id=t.feed_id AND r.route_id=t.route_id
      JOIN feeds f ON f.feed_id=st.feed_id AND f.is_active=1
      JOIN stops s ON s.feed_id=st.feed_id AND s.stop_id=st.stop_id
      WHERE s.location_type IN (0,4)
        AND s.lat BETWEEN 30 AND 40
        AND s.lon BETWEEN 120 AND 135
      ORDER BY st.feed_id, st.stop_id
    """
    for row in con.execute(sql):
        mode = route_mode(row["route_type"], row["agency"])
        if mode not in ("bus", "rail"):
            continue
        key = (row["feed_id"], row["stop_id"])
        node = nodes.setdefault(key, {
            "feed_id": row["feed_id"],
            "stop_id": row["stop_id"],
            "name": row["name"] or row["stop_id"],
            "lat": float(row["lat"]),
            "lon": float(row["lon"]),
            "modes": set(),
            "routes": {"bus": [], "rail": []},
        })
        node["modes"].add(mode)
        route_name = row["short_name"] or row["long_name"] or row["route_id"]
        if route_name not in node["routes"][mode]:
            node["routes"][mode].append(route_name)
    return nodes


def build_bus_grid(bus_nodes, cell_size=0.0025):
    grid = defaultdict(list)
    for node in bus_nodes:
        key = (math.floor(node["lat"] / cell_size), math.floor(node["lon"] / cell_size))
        grid[key].append(node)
    return grid


def nearby_bus_candidates(rail, grid, radius_m, cell_size=0.0025):
    lat_span = radius_m / 110540.0
    lon_span = radius_m / max(10000.0, 111320.0 * math.cos(math.radians(rail["lat"])))
    min_y = math.floor((rail["lat"] - lat_span) / cell_size)
    max_y = math.floor((rail["lat"] + lat_span) / cell_size)
    min_x = math.floor((rail["lon"] - lon_span) / cell_size)
    max_x = math.floor((rail["lon"] + lon_span) / cell_size)
    found = []
    for y in range(min_y, max_y + 1):
        for x in range(min_x, max_x + 1):
            for bus in grid.get((y, x), ()):
                distance = haversine_m(rail["lat"], rail["lon"], bus["lat"], bus["lon"])
                if distance <= radius_m:
                    match = name_match(rail["name"], bus["name"])
                    # Matching stop names help sorting, but do not prove a safe
                    # walking path or a valid station entrance.
                    rank = 0 if match == "이름 일치" else (1 if match else 2)
                    found.append((rank, distance, bus, match))
    found.sort(key=lambda item: (item[0], item[1], item[2]["name"]))
    return found


def main():
    parser = argparse.ArgumentParser(description="B-ROUTE nearby bus/rail candidate audit (read-only)")
    parser.add_argument("--db", required=True, type=Path, help="로컬 SQLite DB 경로")
    parser.add_argument("--max-distance-m", type=int, default=400,
                        help="후보를 조사할 최대 직선거리(기본 400m, 범위 50~1000m)")
    parser.add_argument("--per-station", type=int, default=3,
                        help="철도역마다 출력할 버스 정류장 후보 수(기본 3, 범위 1~10)")
    args = parser.parse_args()

    path = args.db.expanduser().resolve()
    if not path.is_file():
        print(f"DB 파일이 없습니다: {path}", file=sys.stderr)
        return 2
    if not 50 <= args.max_distance_m <= 1000:
        print("--max-distance-m은 50~1000 사이여야 합니다.", file=sys.stderr)
        return 2
    if not 1 <= args.per_station <= 10:
        print("--per-station은 1~10 사이여야 합니다.", file=sys.stderr)
        return 2

    con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=30000")
    try:
        feeds = con.execute(
            "SELECT feed_id,agency FROM feeds WHERE is_active=1 ORDER BY feed_id"
        ).fetchall()
        if not feeds:
            print("활성 GTFS Feed가 없습니다.")
            return 0

        nodes = load_nodes(con)
        print("===== 활성 GTFS Feed별 버스↔철도 근접 정류장 검사 =====")
        print("주의: 직선거리 기반 후보 조사이며 실제 도보 통로·출입구·횡단보도 연결을 보증하지 않습니다.")
        print(f"검사 반경: {args.max_distance_m}m / 역별 출력: 최대 {args.per_station}개")
        total_bus = total_rail = total_pairs = total_rail_with_pair = 0

        for feed in feeds:
            feed_id = feed["feed_id"]
            selected = [n for (fid, _), n in nodes.items() if fid == feed_id]
            bus_nodes = [n for n in selected if "bus" in n["modes"]]
            rail_nodes = [n for n in selected if "rail" in n["modes"]]
            # If a single stop_id serves both modes, it is a direct shared node.
            grid = build_bus_grid(bus_nodes)
            total_bus += len(bus_nodes)
            total_rail += len(rail_nodes)
            pair_count = 0
            rail_with_pair = 0
            buckets = {limit: {"pairs": 0, "rails": 0} for limit in (50, 100, 150, 250, 400)}

            print(f"\n--- Feed {feed_id} / 기관 {feed['agency']} ---")
            print(f"버스 정류장: {len(bus_nodes):,}개 / 철도 정류장: {len(rail_nodes):,}개")

            for rail in sorted(rail_nodes, key=lambda n: (n["name"], n["stop_id"])):
                matches = nearby_bus_candidates(rail, grid, args.max_distance_m)
                if not matches:
                    continue
                rail_with_pair += 1
                pair_count += len(matches)
                for limit in buckets:
                    within = [m for m in matches if m[1] <= limit]
                    if within:
                        buckets[limit]["rails"] += 1
                        buckets[limit]["pairs"] += len(within)

                print(f"\n[철도] {rail['name']} [{rail['stop_id']}]")
                for index, (rank, distance, bus, match) in enumerate(matches[:args.per_station], 1):
                    relation = match or "이름 연관성 없음"
                    shared = " / 동일 정류장 ID" if rail["stop_id"] == bus["stop_id"] else ""
                    routes = ", ".join(bus["routes"]["bus"][:5]) or "-"
                    print(
                        f"  {index}. [버스] {bus['name']} [{bus['stop_id']}] "
                        f"/ 직선거리 {distance:.0f}m / {relation}{shared}"
                    )
                    print(f"     버스 노선: {routes}")

            print("\n거리별 후보 요약:")
            for limit, values in buckets.items():
                print(
                    f"  {limit:>3}m 이내: 후보 쌍 {values['pairs']:,}개 / "
                    f"후보가 있는 철도 정류장 {values['rails']:,}개"
                )
            print(f"  전체 반경 내 후보 쌍: {pair_count:,}개")
            print(f"  전체 반경 내 후보가 있는 철도 정류장: {rail_with_pair:,}개")
            total_pairs += pair_count
            total_rail_with_pair += rail_with_pair

        print("\n===== 전체 요약 =====")
        print(f"활성 Feed: {len(feeds)}개")
        print(f"버스 정류장 노드 합계: {total_bus:,}개")
        print(f"철도 정류장 노드 합계: {total_rail:,}개")
        print(f"최대 반경 내 후보 쌍: {total_pairs:,}개")
        print(f"후보가 있는 철도 정류장 합계: {total_rail_with_pair:,}개")
        print("이 결과는 수동 검토용 후보입니다. 이 검사로 환승 연결을 추가하거나 DB를 수정하지 않았습니다.")
        print("SQLite DB는 읽기 전용으로 열었으며 변경하지 않았습니다.")
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    raise SystemExit(main())
