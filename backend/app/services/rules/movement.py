# -*- coding: utf-8 -*-
"""movement：行军公式与路径（technical-design §10）。

move_hours = distance_km / base_speed
  * terrain_cost * weather_cost * fatigue_cost * command_delay
  [* night_march_factor] [* forced_march.speed_factor⁻¹] [* wounded_drag]

地点邻接来自 config["locations"]（list 或 dict，形如 app/data/locations.json entries），
缺省回落 defaults.DEFAULT_LOCATIONS。纯函数，无 IO。
"""
from __future__ import annotations

import heapq

from app.services.rules.defaults import DEFAULT_LOCATIONS


def normalize_locations(config: dict, state: dict | None = None) -> dict[str, dict]:
    """地点表 → dict[location_key, entry]。优先级：state 内嵌 > config > 内置缺省。"""
    raw = None
    if state is not None:
        raw = (state.get("engine") or {}).get("locations")
    if raw is None:
        raw = config.get("locations")
    if raw is None:
        raw = DEFAULT_LOCATIONS
    if isinstance(raw, dict):
        # 已是 key→entry 映射（或 seed 顶层 {"entries": [...]})
        if "entries" in raw:
            raw = raw["entries"]
        else:
            return {k: dict(v, location_key=k) for k, v in raw.items()}
    return {entry["location_key"]: entry for entry in raw}


def adjacency_map(locations: dict[str, dict]) -> dict[str, dict[str, tuple[float, str]]]:
    """location_key → {邻居: (distance_km, road_type)}。"""
    adj: dict[str, dict[str, tuple[float, str]]] = {}
    for key, entry in locations.items():
        edges = {}
        for edge in entry.get("adjacency") or []:
            edges[edge["to_location_key"]] = (
                float(edge["distance_km"]),
                edge.get("road_type", "mountain_path"),
            )
        adj[key] = edges
    return adj


def band_lookup(value: float, bands: list[list[float]]) -> float:
    """分段系数查表：bands=[[阈值, 系数], ...] 升序；取 value ≥ 阈值的最后一档。"""
    factor = bands[0][1] if bands else 1.0
    for threshold, f in bands:
        if value >= threshold:
            factor = f
        else:
            break
    return factor


def find_path(locations: dict[str, dict], src: str, dst: str) -> list[str]:
    """Dijkstra 最短路（按 distance_km），确定性平局裁决（按 key 字典序）。

    返回含首尾的 location_key 列表；不可达/未知地点抛 ValueError。
    """
    if src not in locations:
        raise ValueError(f"未知地点: {src}")
    if dst not in locations:
        raise ValueError(f"未知地点: {dst}")
    if src == dst:
        return [src]
    adj = adjacency_map(locations)
    heap: list[tuple[float, str, list[str]]] = [(0.0, src, [src])]
    best: dict[str, float] = {src: 0.0}
    while heap:
        dist, node, path = heapq.heappop(heap)
        if node == dst:
            return path
        if dist > best.get(node, float("inf")):
            continue
        for nb in sorted(adj.get(node, {})):
            km, _road = adj[node][nb]
            nd = dist + km
            if nd < best.get(nb, float("inf")):
                best[nb] = nd
                heapq.heappush(heap, (nd, nb, path + [nb]))
    raise ValueError(f"地点不可达: {src} → {dst}")


def path_legs(locations: dict[str, dict], path: list[str]) -> list[tuple[str, str, float, str]]:
    """path → [(from, to, distance_km, road_type), ...]。"""
    adj = adjacency_map(locations)
    legs = []
    for a, b in zip(path, path[1:]):
        if b not in adj.get(a, {}):
            raise ValueError(f"非邻接航段: {a} → {b}")
        km, road = adj[a][b]
        legs.append((a, b, km, road))
    return legs


def move_hours(
    distance_km: float,
    echelon: str,
    road_type: str,
    weather: str,
    fatigue: float,
    priority: str,
    config: dict,
    *,
    night: bool = False,
    forced: bool = False,
    wounded: int = 0,
) -> float:
    """单航段行军小时数（technical-design §10 公式 + 修正系数）。"""
    mv = config.get("movement") or {}
    base_speed = (mv.get("base_speed_kmh") or {}).get(echelon, 4.0)
    terrain_cost = (mv.get("terrain_cost") or {}).get(road_type, 1.5)
    weather_cost = (mv.get("weather_cost") or {}).get(weather, 1.0)
    fatigue_cost = band_lookup(fatigue, mv.get("fatigue_cost_bands") or [[0, 1.0]])
    command_delay = (mv.get("command_delay") or {}).get(priority, 1.0)
    hours = distance_km / base_speed * terrain_cost * weather_cost * fatigue_cost * command_delay
    if night:
        hours *= mv.get("night_march_factor", 1.25)
    if forced:
        hours /= (mv.get("forced_march") or {}).get("speed_factor", 1.3)
    if wounded > 0:
        hours *= 1.0 + wounded / 1000.0 * mv.get("wounded_drag_factor_per_1000", 0.06)
    return round(hours, 2)


def march_plan(
    locations: dict[str, dict],
    unit: dict,
    dst: str,
    weather: str,
    priority: str,
    config: dict,
    *,
    night: bool = False,
    forced: bool = False,
) -> dict:
    """整段行军计划：{"path", "total_km", "total_hours", "fatigue_delta"}。"""
    src = unit.get("location_key")
    if src is None:
        raise ValueError(f"单位 {unit.get('unit_key')} 不在驻点（行军中），无法规划新行军")
    path = find_path(locations, src, dst)
    legs = path_legs(locations, path)
    total_km = 0.0
    total_hours = 0.0
    for _a, _b, km, road in legs:
        total_km += km
        total_hours += move_hours(
            km, unit.get("echelon", "CORPS"), road, weather,
            unit.get("fatigue", 0), priority, config,
            night=night, forced=forced, wounded=int(unit.get("wounded", 0)),
        )
    mv = config.get("movement") or {}
    fatigue_per_hour = (mv.get("forced_march") or {}).get("fatigue_per_hour", 4) if forced else 1.5
    return {
        "path": path,
        "total_km": round(total_km, 2),
        "total_hours": round(total_hours, 2),
        "fatigue_delta": int(round(total_hours * fatigue_per_hour)),
    }
