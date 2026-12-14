# -*- coding: utf-8 -*-
"""Held-out A–X–B PPA validation on processed Nanjing signaling data."""
from __future__ import annotations

import csv
import json
import math
import os
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime

import numpy as np
from pyproj import Transformer
from scipy.sparse import bmat, csr_matrix
from scipy.sparse.csgraph import dijkstra
from shapely.geometry import Point, LineString
from shapely.ops import transform as shp_transform
from transport_modes import CARBON_BUDGET_MODE_SPEEDS_KMH, TRANSPORT_PARAMETER_VERSION

SRC = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "POI", "Nanjing", "Users_signaling.geojson",
)
OUT_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "POI", "Nanjing", "ppa_validation_results_route_sample_union",
)
CKPT_PATH = os.path.join(OUT_DIR, f"ppa_validation_checkpoint_{TRANSPORT_PARAMETER_VERSION}.jsonl")

EARTH_R = 6371000.0
MIN_STAY_MIN = 5.0
MIN_SEP_M = 80.0
POS_TOL_M = 100.0
BUFFER_M_LIST = (500.0, 1000.0)
N_BOOT = 1000
PPA_TOL_M = 100.0
_TO_UTM50 = Transformer.from_crs("EPSG:4326", "EPSG:32650", always_xy=True)

MODE_MAP = {
    "slow": "walk",
    "walk": "walk",
    "foot": "walk",
    "bike": "bike",
    "metro": "metro",
    "subway": "metro",
    "car": "drive",
    "drive": "drive",
    "public": "bus",
    "bus": "bus",
}
MODE_SPEED_KMH = {**CARBON_BUDGET_MODE_SPEEDS_KMH, "car": CARBON_BUDGET_MODE_SPEEDS_KMH["drive"]}
MODE_VMAX_KMH = {
    "walk": 8.0,
    "bike": 20.0,
    "bus": 40.0,
    "metro": 45.0,
    "drive": 80.0,
}
POI_CAT = {
    "SHOPPING&DINING3": "shopping",
    "CULTURE4": "recreation",
    "SCHOOLING5": "education",
    "MEDICAL6": "medical",
    "home": "home",
    "second": "second",
    "work": "work",
    "No POI found": None,
}


def parse_val(line: str) -> str:
    return line.split(":", 1)[1].strip().rstrip(",").strip().strip('"')


def haversine_m(lon1, lat1, lon2, lat2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(min(1.0, math.sqrt(a)))


def parse_dt(date_s, time_s):
    return datetime.strptime(f"{date_s} {time_s}", "%Y-%m-%d %H:%M:%S")


def infer_mode(raw_mode, velocity_ms):
    key = MODE_MAP.get(str(raw_mode).strip().lower(), "walk")
    if key == "walk" and velocity_ms is not None:
        try:
            v = float(velocity_ms)
            if v >= 3.0:
                return "bike"
        except (TypeError, ValueError):
            pass
    return key


def map_poi(raw):
    if raw is None:
        return None
    return POI_CAT.get(raw, None)


def load_trips(path):
    trips = []
    cur = {}
    coords = None
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            s = line.lstrip()
            if s.startswith('"coordinates"'):
                coords = []
            elif coords is not None and s[:1].isdigit() or (coords is not None and s.startswith("-")):
                try:
                    coords.append(float(s.strip().rstrip(",")))
                except ValueError:
                    pass
                if len(coords) >= 2:
                    cur["lon"], cur["lat"] = coords[0], coords[1]
                    coords = None
            elif s.startswith('"userId"'):
                cur["userId"] = parse_val(s)
            elif s.startswith('"type"'):
                v = parse_val(s)
                if v in ("origin", "destination"):
                    cur["kind"] = v
            elif s.startswith('"date"'):
                cur["date"] = parse_val(s)
            elif s.startswith('"time"'):
                cur["time"] = parse_val(s)
            elif s.startswith('"poi_type"'):
                cur["poi_type"] = parse_val(s)
            elif s.startswith('"travel_mode"'):
                cur["travel_mode"] = parse_val(s)
            elif s.startswith('"travel_time"'):
                try:
                    cur["travel_time"] = float(parse_val(s))
                except ValueError:
                    cur["travel_time"] = None
            elif s.startswith('"velocity"'):
                try:
                    cur["velocity"] = float(parse_val(s))
                except ValueError:
                    cur["velocity"] = None
            elif s.startswith('"total_distance"'):
                try:
                    cur["total_distance"] = float(parse_val(s))
                except ValueError:
                    cur["total_distance"] = None
            elif s.startswith("}") and "kind" in cur and "userId" in cur:
                trips.append(cur)
                cur = {}
    return trips


def pair_od(trips):
    """Pair consecutive origin-destination records per user (file order)."""
    by_user = defaultdict(list)
    for rec in trips:
        by_user[rec["userId"]].append(rec)
    od = []
    for uid, recs in by_user.items():
        i = 0
        while i < len(recs) - 1:
            a, b = recs[i], recs[i + 1]
            if a.get("kind") == "origin" and b.get("kind") == "destination":
                od.append((a, b))
                i += 2
            else:
                i += 1
    return od


def build_day_stops(od_pairs):
    """Merge OD into stay nodes per (user, date)."""
    days = defaultdict(list)
    for o, d in od_pairs:
        uid = o["userId"]
        date = o.get("date") or d.get("date")
        days[(uid, date)].append((o, d))

    out = {}
    for key, pairs in days.items():
        pairs.sort(key=lambda x: parse_dt(x[0]["date"], x[0]["time"]))
        stops = []
        for i, (o, d) in enumerate(pairs):
            o_dt = parse_dt(o["date"], o["time"])
            d_dt = parse_dt(d["date"], d["time"])
            mode = infer_mode(o.get("travel_mode") or d.get("travel_mode"), o.get("velocity"))
            if i == 0:
                stops.append({
                    "lon": o["lon"], "lat": o["lat"],
                    "poi": o.get("poi_type"),
                    "arrive": None,
                    "leave": o_dt,
                    "mode_out": mode,
                })
            else:
                prev = stops[-1]
                dist = haversine_m(prev["lon"], prev["lat"], o["lon"], o["lat"])
                if dist <= MIN_SEP_M:
                    prev["leave"] = o_dt
                    prev["mode_out"] = mode
                    if prev.get("poi") in (None, "No POI found"):
                        prev["poi"] = o.get("poi_type")
                else:
                    stops.append({
                        "lon": o["lon"], "lat": o["lat"],
                        "poi": o.get("poi_type"),
                        "arrive": prev["leave"],
                        "leave": o_dt,
                        "mode_out": mode,
                    })
            stops.append({
                "lon": d["lon"], "lat": d["lat"],
                "poi": d.get("poi_type"),
                "arrive": d_dt,
                "leave": None,
                "mode_in": mode,
                "travel_time_s": o.get("travel_time"),
                "velocity": o.get("velocity"),
            })
        # merge dest with next origin if same place
        merged = []
        for st in stops:
            if merged:
                last = merged[-1]
                dist = haversine_m(last["lon"], last["lat"], st["lon"], st["lat"])
                if dist <= MIN_SEP_M:
                    if st.get("arrive") and (last.get("arrive") is None or st["arrive"] < last["arrive"]):
                        last["arrive"] = st["arrive"]
                    if st.get("leave"):
                        last["leave"] = st["leave"]
                    if st.get("mode_out"):
                        last["mode_out"] = st["mode_out"]
                    if st.get("mode_in"):
                        last["mode_in"] = st["mode_in"]
                    if last.get("poi") in (None, "No POI found") and st.get("poi"):
                        last["poi"] = st["poi"]
                    continue
            merged.append(st)
        out[key] = merged
    return out


def point_to_segment_m(px, py, ax, ay, bx, by):
    """Approximate meters from P to segment AB using local equirectangular."""
    lat0 = math.radians((ay + by + py) / 3.0)
    kx = EARTH_R * math.cos(lat0) * math.pi / 180.0
    ky = EARTH_R * math.pi / 180.0
    axm, aym = ax * kx, ay * ky
    bxm, bym = bx * kx, by * ky
    pxm, pym = px * kx, py * ky
    vx, vy = bxm - axm, bym - aym
    wx, wy = pxm - axm, pym - aym
    vv = vx * vx + vy * vy
    t = 0.0 if vv <= 1e-9 else max(0.0, min(1.0, (wx * vx + wy * vy) / vv))
    dx, dy = pxm - (axm + t * vx), pym - (aym + t * vy)
    return math.hypot(dx, dy)


def ellipse_area_m2(budget_m, d_ab):
    a = budget_m / 2.0
    c = d_ab / 2.0
    if a <= c + 1e-6:
        return 0.0
    b = math.sqrt(max(0.0, a * a - c * c))
    return math.pi * a * b


def buffer_area_m2(d_ab, width_m):
    return d_ab * 2.0 * width_m + math.pi * width_m * width_m


HOME_POI = "home"
WORK_POI = "work"  # 停留超过 4 小时的 second 已改标为 work
_MAX_USERS = int(os.environ.get("PPA_MAX_USERS", "0") or 0)


def extract_triples(day_stops):
    """仅保留 居住地(home) → 中间活动 X → 工作地(work) 样本。
    A 取 X 之前最近的 home，B 取 X 之后最近的 work；X 本身不是 home/work。
    """
    triples = []
    n_users = len({k[0] for k in day_stops})
    n_user_days = len(day_stops)
    n_chains = 0
    n_stops_ok = 0
    n_home_work_days = 0
    for (uid, date), stops in day_stops.items():
        if len(stops) >= 3:
            n_stops_ok += 1
            n_chains += 1
        has_home = any(st.get("poi") == HOME_POI for st in stops)
        has_work = any(st.get("poi") == WORK_POI for st in stops)
        if has_home and has_work:
            n_home_work_days += 1
        n = len(stops)
        for j in range(1, n - 1):
            X = stops[j]
            if X.get("poi") in (HOME_POI, WORK_POI):
                continue
            A = None
            for i in range(j - 1, -1, -1):
                if stops[i].get("poi") == HOME_POI:
                    A = stops[i]
                    break
            B = None
            for k in range(j + 1, n):
                if stops[k].get("poi") == WORK_POI:
                    B = stops[k]
                    break
            if A is None or B is None:
                continue
            if A.get("leave") is None or B.get("arrive") is None or X.get("arrive") is None:
                continue
            d_ax = haversine_m(A["lon"], A["lat"], X["lon"], X["lat"])
            d_xb = haversine_m(X["lon"], X["lat"], B["lon"], B["lat"])
            d_ab = haversine_m(A["lon"], A["lat"], B["lon"], B["lat"])
            if min(d_ax, d_xb, d_ab) < MIN_SEP_M:
                continue
            t_avail = (B["arrive"] - A["leave"]).total_seconds()
            if t_avail <= 0:
                continue
            mode = X.get("mode_in") or A.get("mode_out") or "walk"
            v_ms = MODE_SPEED_KMH[mode] / 3.6
            budget_m = v_ms * t_avail
            stay_s = None
            if X.get("leave") and X.get("arrive"):
                stay_s = (X["leave"] - X["arrive"]).total_seconds()
            t_ax = (X["arrive"] - A["leave"]).total_seconds()
            t_xb = None
            if X.get("leave"):
                t_xb = (B["arrive"] - X["leave"]).total_seconds()
            cat = map_poi(X.get("poi"))
            identifiable = cat in ("shopping", "recreation", "education", "medical")

            in_ppa = (d_ax + d_xb) <= (budget_m + POS_TOL_M)
            in_ppa_notol = (d_ax + d_xb) <= budget_m
            circuity = 1.3
            in_ppa_net = (d_ax + d_xb) * circuity <= (budget_m + POS_TOL_M)
            in_buf = {w: point_to_segment_m(X["lon"], X["lat"], A["lon"], A["lat"], B["lon"], B["lat"]) <= w
                      for w in BUFFER_M_LIST}

            # independent feasibility
            vmax = MODE_VMAX_KMH[mode] / 3.6
            time_ok = True
            if t_ax <= 0:
                time_ok = False
            if t_xb is not None and t_xb <= 0:
                time_ok = False
            stay_ok = stay_s is not None and stay_s >= MIN_STAY_MIN * 60.0
            speed_ok = True
            if t_ax > 0 and d_ax / t_ax > vmax * 1.5:
                speed_ok = False
            if t_xb is not None and t_xb > 0 and d_xb / t_xb > vmax * 1.5:
                speed_ok = False
            feasible = time_ok and stay_ok and speed_ok

            triples.append({
                "userId": uid,
                "date": date,
                "mode": mode,
                "poi_A": A.get("poi"),
                "poi_B": B.get("poi"),
                "poi_raw": X.get("poi"),
                "poi_cat": cat,
                "identifiable": identifiable,
                "t_avail_s": t_avail,
                "stay_s": stay_s,
                "d_ax": d_ax, "d_xb": d_xb, "d_ab": d_ab,
                "budget_m": budget_m,
                "in_ppa": in_ppa,
                "in_ppa_notol": in_ppa_notol,
                "in_ppa_net": in_ppa_net,
                "in_buf500": in_buf[500.0],
                "in_buf1000": in_buf[1000.0],
                "feasible": feasible,
                "ppa_area_m2": ellipse_area_m2(budget_m, d_ab),
                "buf500_area_m2": buffer_area_m2(d_ab, 500.0),
                "buf1000_area_m2": buffer_area_m2(d_ab, 1000.0),
            })
    return triples, n_users, n_user_days, n_chains, n_stops_ok, n_home_work_days


def rate(xs):
    xs = list(xs)
    return float(np.mean(xs)) if xs else float("nan")


def cluster_bootstrap(triples, field, n_boot=N_BOOT, subtract=None):
    """Sample users with replacement; keep their actual numbers of points or chains."""
    totals, counts = Counter(), Counter()
    for r in triples:
        uid = r["userId"]
        totals[uid] += int(r[field]) - (int(r[subtract]) if subtract else 0)
        counts[uid] += 1
    users = sorted(counts)
    if not users:
        return (float("nan"),) * 3
    hits = np.array([totals[u] for u in users])
    sizes = np.array([counts[u] for u in users])
    draws = np.random.default_rng(42).integers(len(users), size=(n_boot, len(users)))
    stats = hits[draws].sum(axis=1) / sizes[draws].sum(axis=1)
    lo, hi = np.percentile(stats, [2.5, 97.5])
    return float(hits.sum() / sizes.sum()), float(lo), float(hi)


def _dedupe_chains(triples):
    groups = defaultdict(list)
    for t in triples:
        groups[t["chain_id"]].append(t)
    chains = []
    for stops in groups.values():
        first = stops[0].copy()
        first["chain_all_strict"] = all(s["in_ppa_notol"] for s in stops)
        first["chain_all_network"] = all(s["in_ppa_network"] for s in stops)
        first["chain_space_and_time"] = first["chain_all_in_ppa"] and first["chain_network_fits"]
        first["chain_network_points_and_time"] = first["chain_all_network"] and first["chain_network_fits"]
        chains.append(first)
    return chains


def _ci_block(triples, field):
    p, lo, hi = cluster_bootstrap(triples, field)
    return {"rate": p, "ci95": [lo, hi], "hits": sum(bool(t[field]) for t in triples),
            "n": len(triples), "n_users": len({t["userId"] for t in triples})}


def summarize(triples, n_users_raw, n_users_stops, n_user_days, n_chains, n_home_work_days=0):
    users = {t["userId"] for t in triples}
    s = {
        "n_users_in_file": n_users_raw,
        "n_user_days": n_user_days,
        "n_user_days_with_3plus_stops": n_chains,
        "n_user_days_with_home_and_work": n_home_work_days,
        "sample_definition": "one chain shares one movable-time budget; points are stops on that chain",
        "n_valid_points": len(triples),
        "n_valid_triples": len(triples),
        "n_users_with_valid_triples": len(users),
    }
    if not triples:
        return s

    chains = _dedupe_chains(triples)
    s["n_chains"] = len(chains)
    s["bootstrap"] = "user-clustered, 1000 resamples, 95% percentile CI; a user is drawn as a whole"
    s["point_ppa_containment"] = _ci_block(triples, "in_ppa")
    s["point_ppa_containment_no_tol"] = _ci_block(triples, "in_ppa_notol")
    s["point_network_state_feasible"] = _ci_block(triples, "in_ppa_network")
    s["point_route500_containment"] = _ci_block(triples, "in_route500")
    s["point_route1000_containment"] = _ci_block(triples, "in_route1000")
    s["point_route_equal_area_containment"] = _ci_block(triples, "in_route_equal")
    diff, dlo, dhi = cluster_bootstrap(triples, "in_ppa", subtract="in_route_equal")
    s["point_ppa_minus_equal_area_route"] = {"rate": diff, "ci95": [dlo, dhi]}

    s["chain_all_in_ppa"] = _ci_block(chains, "chain_all_in_ppa")
    s["chain_all_in_ppa_no_tol"] = _ci_block(chains, "chain_all_strict")
    s["chain_all_individually_network_feasible"] = _ci_block(chains, "chain_all_network")
    s["chain_spatial_and_temporal"] = _ci_block(chains, "chain_space_and_time")
    s["chain_individually_network_feasible_and_temporal"] = _ci_block(chains, "chain_network_points_and_time")
    s["chain_all_in_route500"] = _ci_block(chains, "chain_all_in_route500")
    s["chain_all_in_route1000"] = _ci_block(chains, "chain_all_in_route1000")
    s["chain_all_in_route_equal"] = _ci_block(chains, "chain_all_in_route_equal")
    cdiff, clo, chi = cluster_bootstrap(chains, "chain_all_in_ppa", subtract="chain_all_in_route_equal")
    s["chain_ppa_minus_equal_area_route"] = {"rate": cdiff, "ci95": [clo, chi]}
    s["chain_network_fits_movable_time"] = _ci_block(chains, "chain_network_fits")

    def _area_stats(records, key):
        vals = np.array([r[key] for r in records], dtype=float)
        return {
            "n": int(len(vals)),
            "mean_km2": float(np.mean(vals)) / 1e6,
            "median_km2": float(np.median(vals)) / 1e6,
            "p25_km2": float(np.percentile(vals, 25)) / 1e6,
            "p75_km2": float(np.percentile(vals, 75)) / 1e6,
        }

    users_u = list({t["userId"]: t for t in triples}.values())
    s["n_valid_users_with_nonempty_ppa"] = sum(t["ppa_area_m2"] > 0 for t in users_u)
    s["n_valid_users_without_reference_route"] = sum(t["route500_area_m2"] == 0 for t in users_u)
    s["n_valid_points_without_reference_route"] = sum(t["route500_area_m2"] == 0 for t in triples)
    s["n_valid_chains_without_reference_route"] = sum(t["route500_area_m2"] == 0 for t in chains)
    s["n_chains_without_ordered_network_path"] = sum(t["chain_network_time_s"] is None for t in chains)
    s["temporal_failures_by_mode"] = dict(Counter(t["calc_mode"] for t in chains if not t["chain_network_fits"]))
    s["ppa_area_km2_per_user"] = _area_stats(users_u, "ppa_area_m2")
    s["route500_area_km2_per_user"] = _area_stats(users_u, "route500_area_m2")
    s["route1000_area_km2_per_user"] = _area_stats(users_u, "route1000_area_m2")
    widths = [t["route_equal_width_m"] for t in users_u]
    s["route_equal_width_m_per_user"] = {
        "median": float(np.median(widths)),
        "p25": float(np.percentile(widths, 25)),
        "p75": float(np.percentile(widths, 75)),
    }
    ratios = [
        (t["ppa_area_m2"] / t["route1000_area_m2"]) if t["route1000_area_m2"] > 0 else float("nan")
        for t in users_u
    ]
    s["ppa_over_route1000_area_ratio_per_user"] = {
        "median": float(np.nanmedian(ratios)),
        "p25": float(np.nanpercentile(ratios, 25)),
        "p75": float(np.nanpercentile(ratios, 75)),
    }

    def _time_stats(key):
        vals = np.array([c[key] for c in chains if c[key] is not None], dtype=float) / 3600.0
        return {
            "n": len(vals),
            "median_h": float(np.median(vals)),
            "p25_h": float(np.percentile(vals, 25)),
            "p75_h": float(np.percentile(vals, 75)),
        }

    s["time_chain_hours"] = {
        "anchor": _time_stats("t_anchor_s"),
        "stay": _time_stats("t_stay_chain_s"),
        "movable": _time_stats("t_move_chain_s"),
        "commute": _time_stats("t_commute_s"),
    }

    ident = [t for t in triples if t["identifiable"]]
    cats_all = {t["poi_cat"] for t in ident}
    cats_in = {t["poi_cat"] for t in ident if t["in_ppa"]}
    s["poi_type_match"] = {
        "identifiable_samples": len(ident),
        "categories_identifiable": sorted(cats_all),
        "categories_inside_ppa": sorted(cats_in),
        "rate": (len(cats_in) / len(cats_all)) if cats_all else float("nan"),
        "sample_containment_among_identifiable": rate(t["in_ppa"] for t in ident),
    }

    by_mode = {}
    for mode in sorted({t["mode"] for t in triples}):
        sub = [t for t in triples if t["mode"] == mode]
        sub_c = _dedupe_chains(sub)
        by_mode[mode] = {
            "n_points": len(sub),
            "n_chains": len(sub_c),
            "point_network_state_feasible": rate(t["in_ppa_network"] for t in sub),
            "chain_spatial_and_temporal": rate(t["chain_space_and_time"] for t in sub_c),
            "point_ppa_containment": rate(t["in_ppa"] for t in sub),
            "point_route_equal_containment": rate(t["in_route_equal"] for t in sub),
            "chain_network_fits": rate(t["chain_network_fits"] for t in sub_c),
            "median_ppa_area_km2": float(np.median([t["ppa_area_m2"] for t in {u["userId"]: u for u in sub}.values()])) / 1e6,
        }
    s["by_mode"] = by_mode

    by_cat = {}
    for cat in sorted({t["poi_cat"] for t in ident}):
        sub = [t for t in ident if t["poi_cat"] == cat]
        by_cat[cat] = {
            "n": len(sub),
            "point_network_state_feasible": rate(t["in_ppa_network"] for t in sub),
            "ppa_containment": rate(t["in_ppa"] for t in sub),
            "route_equal_containment": rate(t["in_route_equal"] for t in sub),
            "route1000_containment": rate(t["in_route1000"] for t in sub),
        }
    s["by_poi_category"] = by_cat

    areas = [t["ppa_area_m2"] for t in triples]
    qs = np.quantile(areas, [0, 0.25, 0.5, 0.75, 1.0])
    bins = []
    for i in range(4):
        lo_a, hi_a = qs[i], qs[i + 1]
        if i == 3:
            sub = [t for t in triples if lo_a <= t["ppa_area_m2"] <= hi_a]
        else:
            sub = [t for t in triples if lo_a <= t["ppa_area_m2"] < hi_a]
        bins.append({
            "area_km2_range": [float(lo_a) / 1e6, float(hi_a) / 1e6],
            "n_points": len(sub),
            "ppa_containment": rate(t["in_ppa"] for t in sub),
            "route_equal_containment": rate(t["in_route_equal"] for t in sub),
            "route1000_containment": rate(t["in_route1000"] for t in sub),
        })
    s["containment_by_ppa_area_quartile"] = bins
    return s


def _windows_axb(stops, poi_a, poi_b):
    out = []
    n = len(stops)
    i = 0
    while i < n:
        if stops[i].get("poi") != poi_a:
            i += 1
            continue
        j = i + 1
        while j < n and stops[j].get("poi") != poi_b:
            j += 1
        if j >= n:
            break
        for k in range(i + 1, j):
            x = stops[k]
            if x.get("poi") in (HOME_POI, WORK_POI):
                continue
            if stops[i].get("leave") is None or x.get("arrive") is None or stops[j].get("arrive") is None:
                continue
            out.append((stops[i], x, stops[j]))
        i = j
    return out


def _chains_axb(stops, poi_a, poi_b):
    """One chain is A, the intermediate stops, and B. They share one time budget."""
    out = []
    n = len(stops)
    i = 0
    while i < n:
        if stops[i].get("poi") != poi_a:
            i += 1
            continue
        j = i + 1
        while j < n and stops[j].get("poi") != poi_b:
            j += 1
        if j >= n:
            break
        xs = []
        for k in range(i + 1, j):
            x = stops[k]
            if x.get("poi") in (HOME_POI, WORK_POI):
                continue
            if stops[i].get("leave") is None or stops[j].get("arrive") is None or x.get("arrive") is None:
                continue
            xs.append(x)
        if xs:
            out.append((stops[i], xs, stops[j]))
        i = j
    return out


def _stay_seconds(stop):
    dt = _dt_seconds(stop.get("arrive"), stop.get("leave"))
    if dt is None or dt < 0:
        return 0.0
    return float(dt)


def _equal_area_route_buffer(line_m, target_m2):
    """Round-ended corridor with the same projected area as the street envelope."""
    if line_m is None or target_m2 <= 0:
        return None, 0., 0.
    lo, hi = 0., max(1., 2 * math.sqrt(target_m2))
    for _ in range(40):
        width = (lo + hi) / 2
        corridor = line_m.buffer(width)
        if abs(corridor.area - target_m2) <= max(1e-5, target_m2 * 1e-7):
            break
        if corridor.area < target_m2:
            lo = width
        else:
            hi = width
    return corridor, width, corridor.area


def _median_xy(pts):
    return float(np.median([p[0] for p in pts])), float(np.median([p[1] for p in pts]))


def _poly_area_m2(poly):
    if poly is None or getattr(poly, "is_empty", True):
        return 0.0
    geom_m = shp_transform(_TO_UTM50.transform, poly)
    if geom_m is None or geom_m.is_empty:
        return 0.0
    return float(geom_m.area)


def _contains_tol(poly, lon, lat, tol_m=PPA_TOL_M):
    if poly is None or getattr(poly, "is_empty", True):
        return False, False
    pt = Point(lon, lat)
    strict = bool(poly.covers(pt))
    if tol_m <= 0:
        return strict, strict
    geom_m = shp_transform(_TO_UTM50.transform, poly)
    pt_m = shp_transform(_TO_UTM50.transform, pt)
    return bool(geom_m.buffer(tol_m).covers(pt_m)), strict


def _majority_mode(windows):
    counts = {}
    for a, x, _b in windows:
        m = x.get("mode_in") or a.get("mode_out") or "walk"
        m = str(m).strip().lower() or "walk"
        if m not in MODE_SPEED_KMH:
            m = "walk"
        counts[m] = counts.get(m, 0) + 1
    return max(counts, key=counts.get) if counts else "walk"


def _dt_seconds(a, b):
    if a is None or b is None:
        return None
    return (b - a).total_seconds()


def _json_safe(obj):
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, float) and (np.isnan(obj) or np.isinf(obj)):
        return None
    return obj


def _load_checkpoint():
    done = set()
    triples = []
    n_hw = n_ppa = n_fail = 0
    if not os.path.isfile(CKPT_PATH):
        return done, triples, n_hw, n_ppa, n_fail
    with open(CKPT_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            uid = rec.get("uid")
            if uid is None:
                continue
            done.add(uid)
            n_hw += int(rec.get("hw") or 0)
            n_ppa += int(rec.get("ppa") or 0)
            n_fail += int(rec.get("fail") or 0)
            triples.extend(rec.get("rows") or [])
    print(f"resume checkpoint: users={len(done)} samples={len(triples)}", flush=True)
    return done, triples, n_hw, n_ppa, n_fail


def _append_checkpoint(rec):
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(CKPT_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(_json_safe(rec), ensure_ascii=False) + "\n")


def _drive_after_pickup(graph, at_parking, parking_nodes):
    """Earliest driving labels after retrieving the same vehicle at a possible parking site."""
    n = graph.shape[0]
    seeds = np.full(n, np.inf)
    np.minimum.at(seeds, parking_nodes, at_parking)
    valid = np.flatnonzero(np.isfinite(seeds))
    arcs = csr_matrix((seeds[valid], (np.zeros(len(valid), dtype=int), valid)), shape=(1, n))
    augmented = bmat([[graph, None], [arcs, csr_matrix((1, 1))]], format='csr')
    return dijkstra(augmented, indices=n)[:n]


def _ordered_chain_seconds(calc, mode, xy):
    """Minimum time to visit all observed stops in sequence on the current supernetwork."""
    from network_ppa import _attach_trip_sites, _mode_network, _parking_links, _snap
    from transport_modes import speed_ms
    network = _mode_network(calc, mode)
    if network is None:
        return np.inf
    walk_speed = speed_ms('walk')
    if mode != 'car':
        network, nodes, offset = _attach_trip_sites(network, xy, mode)
        seconds = (offset[0] + offset[-1] + 2 * offset[1:-1].sum()) / walk_speed
        for a, b in zip(nodes, nodes[1:]):
            if a != b:
                seconds += dijkstra(network.graph, indices=a)[b]
        return float(seconds)

    walk = _mode_network(calc, 'walk')
    links = _parking_links(calc, network, walk)
    if links is None:
        return np.inf
    _, drive_nodes, hubs, access = links
    (src, dst), anchor_offsets = _snap(network.index, [xy[0], xy[-1]])
    (walk_dest,), (dest_offset,) = _snap(walk.index, [xy[-1]])
    walk_to_end = dijkstra(walk.reverse, indices=walk_dest) + dest_offset / walk_speed
    if len(xy) == 2:
        drive = dijkstra(network.graph, indices=src)
        finish = np.min(drive[drive_nodes] + access + walk_to_end[hubs], initial=np.inf)
        return float(anchor_offsets[0]/walk_speed + min(finish, drive[dst] + anchor_offsets[1]/walk_speed))
    stops, offsets = _snap(walk.index, xy[1:-1])
    # End a walking excursion after any consecutive group of visits. Both
    # ends of each excursion use the same lot; the car can move between groups.
    count = len(stops)
    pickups = np.full((count + 1, len(hubs)), np.inf)
    to_stop, from_stop, adjacent = [], [], np.zeros(count)
    for j, stop in enumerate(stops):
        outward = dijkstra(walk.graph, indices=stop)
        inward = outward if walk.symmetric else dijkstra(walk.reverse, indices=stop)
        to_stop.append(inward[hubs])
        from_stop.append(outward[hubs])
        if j + 1 < count:
            adjacent[j + 1] = outward[stops[j + 1]]
    walk_finish = np.inf
    for i in range(count):
        drive = (dijkstra(network.graph, indices=src) if i == 0
                 else _drive_after_pickup(network.graph, pickups[i], drive_nodes))
        enter = drive[drive_nodes] + access + to_stop[i]
        through = 0.
        for j in range(i, count):
            if j > i:
                through += adjacent[j]
            np.minimum(pickups[j+1], enter + through + from_stop[j] + access, out=pickups[j+1])
        walk_finish = min(walk_finish, np.min(enter + through, initial=np.inf) + walk_to_end[stops[-1]])
    last_leg = dijkstra(network.reverse, indices=dst)[drive_nodes]
    drive_finish = np.min(pickups[count] + last_leg, initial=np.inf) + anchor_offsets[1]/walk_speed
    return float(min(drive_finish, walk_finish) + (anchor_offsets[0] + 2*offsets.sum()) / walk_speed)


def build_user_ppas(day_stops):
    """每个用户一个 home–work 或 work–home 网络时空棱柱 PPA。"""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from city_engine import get_shared_calculator
    from network_ppa import anchored_ppa, unrestricted_reference
    from transport_modes import normalize_route_mode_for_calc

    by_user = defaultdict(list)
    for (uid, date), stops in day_stops.items():
        by_user[uid].append((date, stops))

    done, triples, n_users_hw, n_users_ppa, n_fail = _load_checkpoint()
    uids = sorted(by_user)
    if _MAX_USERS > 0:
        uids = uids[:_MAX_USERS]
    if done == set(uids):
        return triples, n_users_hw, n_users_ppa, n_fail
    print("loading shared CarbonBudgetCalculator (南京)…", flush=True)
    calc = get_shared_calculator("南京")
    if calc is None:
        raise RuntimeError("无法加载南京 CarbonBudgetCalculator")
    n_all = len(uids)
    t0 = time.time()

    for ui, uid in enumerate(uids, 1):
        if uid in done:
            if ui % 50 == 0 or ui == n_all:
                print(
                    f"  users {ui}/{n_all}  (skip done) hw={n_users_hw} ppa={n_users_ppa} "
                    f"samples={len(triples)} fail={n_fail}  {time.time() - t0:.0f}s",
                    flush=True,
                )
            continue
        homes, works = [], []
        hw, wh = [], []
        user_rows = []
        hw_flag = ppa_flag = fail_flag = 0
        for date, stops in by_user[uid]:
            for s in stops:
                s["date"] = date
                if s.get("poi") == HOME_POI:
                    homes.append((s["lon"], s["lat"]))
                elif s.get("poi") == WORK_POI:
                    works.append((s["lon"], s["lat"]))
            hw.extend(_chains_axb(stops, HOME_POI, WORK_POI))
            wh.extend(_chains_axb(stops, WORK_POI, HOME_POI))

        if not homes or not works:
            _append_checkpoint({"uid": uid, "hw": 0, "ppa": 0, "fail": 0, "rows": []})
            continue
        n_users_hw += 1
        hw_flag = 1
        n_hw = sum(len(xs) for _a, xs, _b in hw)
        n_wh = sum(len(xs) for _a, xs, _b in wh)
        if n_wh > n_hw:
            chains, poi_a, poi_b = wh, WORK_POI, HOME_POI
            origin_xy, dest_xy = _median_xy(works), _median_xy(homes)
        else:
            chains, poi_a, poi_b = hw, HOME_POI, WORK_POI
            origin_xy, dest_xy = _median_xy(homes), _median_xy(works)
        prepared = []
        for a, xs, b in chains:
            t_anchor = _dt_seconds(a.get("leave"), b.get("arrive"))
            if t_anchor is None or t_anchor <= 0:
                continue
            t_stay = float(sum(_stay_seconds(x) for x in xs))
            t_move = max(0.0, t_anchor - t_stay)
            prepared.append((a, xs, b, t_anchor, t_stay, t_move))
        if not prepared:
            _append_checkpoint({"uid": uid, "hw": 1, "ppa": 0, "fail": 0, "rows": []})
            continue

        mode_counts = {}
        for a, xs, _b, *_rest in prepared:
            for x in xs:
                m = x.get("mode_in") or a.get("mode_out") or "walk"
                m = str(m).strip().lower() or "walk"
                if m not in MODE_SPEED_KMH:
                    m = "walk"
                mode_counts[m] = mode_counts.get(m, 0) + 1
        raw_mode = max(mode_counts, key=mode_counts.get) if mode_counts else "walk"
        calc_mode = normalize_route_mode_for_calc(raw_mode)
        t_move_user_s = float(np.median([item[5] for item in prepared]))
        t_move_user_min = t_move_user_s / 60.0

        origin_pt = Point(origin_xy[0], origin_xy[1])
        dest_pt = Point(dest_xy[0], dest_xy[1])
        try:
            result = anchored_ppa(calc, origin_pt, dest_pt, calc_mode, t_move_user_min)
        except Exception as e:
            if n_fail < 8:
                print(f"  ppa fail {uid} {type(e).__name__}: {e}", flush=True)
            n_fail += 1
            _append_checkpoint({"uid": uid, "hw": 1, "ppa": 0, "fail": 1, "rows": []})
            continue
        poly, prism = result["polygon"], result.get("prism")
        ppa_flag = int(poly is not None and not poly.is_empty)
        n_users_ppa += ppa_flag
        t_commute_min = result.get("network_direct_min")
        route_coords = result.get("route_coords")
        if route_coords is None:
            reference = unrestricted_reference(calc, origin_xy, dest_xy, calc_mode)
            route_coords = reference.get("route_coords")
            t_commute_min = reference.get("network_direct_min")
        elastic_min = max(0.0, t_move_user_min - t_commute_min) if t_commute_min is not None else None
        poly_m = shp_transform(_TO_UTM50.transform, poly) if ppa_flag else None
        area_m2 = poly_m.area if ppa_flag else 0.
        padded = poly_m.buffer(PPA_TOL_M) if ppa_flag else None
        line_m = None
        if route_coords:
            coords_m = [_TO_UTM50.transform(lon, lat) for lat, lon in route_coords]
            line_m = LineString(coords_m) if len(coords_m) > 1 else Point(coords_m[0])
        route500 = line_m.buffer(500) if line_m is not None else None
        route1000 = line_m.buffer(1000) if line_m is not None else None
        route_equal, equal_w, equal_area = _equal_area_route_buffer(line_m, area_m2)
        area500 = route500.area if route500 is not None else 0.
        area1000 = route1000.area if route1000 is not None else 0.
        d_ab = haversine_m(origin_xy[0], origin_xy[1], dest_xy[0], dest_xy[1])

        for chain_i, (a, xs, b, t_anchor, t_stay, t_move) in enumerate(prepared):
            stops_xy = [(a["lon"], a["lat"])] + [(x["lon"], x["lat"]) for x in xs] + [(b["lon"], b["lat"])]
            chain_network_s = _ordered_chain_seconds(calc, calc_mode, stops_xy)
            chain_fits = bool(chain_network_s <= t_move + 60.0)
            chain_id = f"{uid}|{a.get('date')}|{poi_a}-{poi_b}|{chain_i}"
            flags = []
            kept = []
            for x in xs:
                d_ax = haversine_m(a["lon"], a["lat"], x["lon"], x["lat"])
                d_xb = haversine_m(x["lon"], x["lat"], b["lon"], b["lat"])
                if min(d_ax, d_xb, d_ab) < MIN_SEP_M:
                    continue
                pt = Point(*_TO_UTM50.transform(x["lon"], x["lat"]))
                in_ppa, in_strict, in500, in1000, in_eq = [
                    geom is not None and bool(geom.covers(pt))
                    for geom in (padded, poly_m, route500, route1000, route_equal)]
                flags.append((in_ppa, in500, in1000, in_eq))
                kept.append((x, d_ax, d_xb, in_ppa, in_strict, in500, in1000, in_eq))
            if not kept:
                continue
            all_ppa = all(f[0] for f in flags)
            all_500 = all(f[1] for f in flags)
            all_1000 = all(f[2] for f in flags)
            all_eq = all(f[3] for f in flags)
            for x_index, (x, d_ax, d_xb, in_ppa, in_strict, in500, in1000, in_eq) in enumerate(kept):
                cat = map_poi(x.get("poi"))
                via_s = prism.poi_travel_seconds([[x["lon"], x["lat"]]])[0] if prism is not None else np.inf
                rec = {
                    "userId": uid,
                    "date": a.get("date") or str(a.get("leave")),
                    "chain_id": chain_id,
                    "x_index": x_index,
                    "n_x_in_chain": len(kept),
                    "mode": raw_mode,
                    "calc_mode": calc_mode,
                    "direction": f"{poi_a}-{poi_b}",
                    "poi_A": poi_a,
                    "poi_B": poi_b,
                    "poi_X": x.get("poi"),
                    "poi_cat": cat or "",
                    "identifiable": cat in ("shopping", "recreation", "education", "medical"),
                    "t_anchor_s": t_anchor,
                    "t_stay_chain_s": t_stay,
                    "t_move_chain_s": t_move,
                    "t_move_user_s": t_move_user_s,
                    "t_commute_s": t_commute_min * 60.0 if t_commute_min is not None else None,
                    "elastic_user_s": elastic_min * 60.0 if elastic_min is not None else None,
                    "stay_s": _stay_seconds(x),
                    "chain_network_time_s": chain_network_s if np.isfinite(chain_network_s) else None,
                    "d_ax": d_ax,
                    "d_xb": d_xb,
                    "d_ab": d_ab,
                    "in_ppa": in_ppa,
                    "in_ppa_notol": in_strict,
                    "in_ppa_network": bool(via_s <= t_move_user_s + 1e-7),
                    "in_route500": in500,
                    "in_route1000": in1000,
                    "in_route_equal": in_eq,
                    "chain_all_in_ppa": all_ppa,
                    "chain_all_in_route500": all_500,
                    "chain_all_in_route1000": all_1000,
                    "chain_all_in_route_equal": all_eq,
                    "chain_network_fits": chain_fits,
                    "ppa_area_m2": area_m2,
                    "route500_area_m2": area500,
                    "route1000_area_m2": area1000,
                    "route_equal_area_m2": equal_area,
                    "route_equal_width_m": equal_w,
                }
                user_rows.append(rec)
                triples.append(rec)

        _append_checkpoint({
            "uid": uid, "hw": hw_flag, "ppa": ppa_flag, "fail": fail_flag, "rows": user_rows,
        })
        if ui % 10 == 0 or ui == n_all or ui <= 3:
            print(
                f"  users {ui}/{n_all}  hw={n_users_hw} ppa={n_users_ppa} "
                f"samples={len(triples)} fail={n_fail}  {time.time() - t0:.0f}s",
                flush=True,
            )

    return triples, n_users_hw, n_users_ppa, n_fail


REPORT_METRICS = {
    "point_network_state_feasible": "停留点 · 超级网络时间可达",
    "point_ppa_containment": "停留点 · PPA 包络覆盖（100 米容差）",
    "point_ppa_containment_no_tol": "停留点 · PPA 包络覆盖（无容差）",
    "point_route500_containment": "停留点 · 500 米通勤走廊",
    "point_route1000_containment": "停留点 · 1000 米通勤走廊",
    "point_route_equal_area_containment": "停留点 · 等面积通勤走廊",
    "chain_all_individually_network_feasible": "活动链 · 每个停留点单独经停可达",
    "chain_all_in_ppa": "活动链 · 所有停留点落在 PPA 包络内（100 米容差）",
    "chain_all_in_ppa_no_tol": "活动链 · 所有停留点落在 PPA 包络内（无容差）",
    "chain_all_in_route500": "活动链 · 所有停留点落在 500 米通勤走廊内",
    "chain_all_in_route1000": "活动链 · 所有停留点落在 1000 米通勤走廊内",
    "chain_all_in_route_equal": "活动链 · 所有停留点落在等面积通勤走廊内",
    "chain_network_fits_movable_time": "活动链 · 按观测顺序出行且满足时间预算（60 秒容差）",
    "chain_spatial_and_temporal": "活动链 · 同时满足包络覆盖（100 米）与按序出行时间（60 秒）",
    "chain_individually_network_feasible_and_temporal": "活动链 · 同时满足单点超级网络可达与按序出行时间（60 秒）",
}


def _paired_metrics(triples):
    historical = os.path.join(os.path.dirname(SRC), "ppa_validation_results_v2", "ppa_validation_checkpoint.jsonl")
    if not os.path.isfile(historical):
        return None
    with open(historical, encoding="utf-8") as stream:
        keys = {(r["chain_id"], r["x_index"]) for line in stream for r in json.loads(line)["rows"]}
    rows = [r for r in triples if (r["chain_id"], r["x_index"]) in keys]
    if not rows:
        return None
    stats = summarize(rows, None, None, None, None)
    return {key: stats[key] for key in (*REPORT_METRICS, "n_valid_points", "n_chains",
                                        "n_users_with_valid_triples", "n_valid_users_with_nonempty_ppa",
                                        "point_ppa_minus_equal_area_route", "chain_ppa_minus_equal_area_route")} | {
        "historical_point_count": len(keys), "historical_checkpoint": historical}


def main():
    print("loading", SRC, flush=True)
    trips = load_trips(SRC)
    print("records", len(trips), flush=True)
    od = pair_od(trips)
    print("od_pairs", len(od), flush=True)
    users_raw = {o["userId"] for o, _ in od}
    day_stops = build_day_stops(od)
    n_user_days = len(day_stops)
    n_stops_ok = sum(1 for v in day_stops.values() if len(v) >= 3)
    triples, n_users_hw, n_users_ppa, n_fail = build_user_ppas(day_stops)
    print(
        f"samples {len(triples)} users_hw {n_users_hw} users_ppa {n_users_ppa} fail {n_fail}",
        flush=True,
    )
    hw_days = sum({HOME_POI, WORK_POI}.issubset({s.get('poi') for s in stops}) for stops in day_stops.values())
    summary = summarize(triples, len(users_raw), n_users_ppa, n_user_days, n_stops_ok, hw_days)
    summary["n_signaling_records"] = len(trips)
    summary["transport_parameter_version"] = TRANSPORT_PARAMETER_VERSION
    summary["mode_speeds_kmh"] = CARBON_BUDGET_MODE_SPEEDS_KMH.copy()
    summary["n_od_pairs"] = len(od)
    dates = [d for _, d in day_stops]
    summary["observation_dates"] = [min(dates), max(dates)]
    summary["n_users_with_home_and_work"] = n_users_hw
    summary["n_users_with_platform_ppa"] = n_users_ppa
    summary["n_ppa_build_fail"] = n_fail
    dirs = Counter(t["direction"] for t in triples)
    summary["n_points_by_direction"] = dict(dirs)
    summary["generated_at"] = datetime.now().isoformat(timespec="seconds")
    summary["source"] = SRC
    paired = _paired_metrics(triples)
    if paired:
        summary["historical_common_sample"] = paired
    summary["notes"] = {
        "sample": "每用户一个 PPA，方向取中间停驻更多的 home→work 或 work→home。一条活动链上的全部中间点共用同一段可移动时间。",
        "ppa_definition": "单空档多状态超级网络。预算为链级可移动时间的用户中位数；in_ppa 是包络覆盖，in_ppa_network 是经停点在相容状态下的路网时间可达性。",
        "t_anchor": "B.arrive - A.leave，锚点之间的总时间",
        "t_stay": "该链全部中间活动停留时间之和",
        "t_move": "t_anchor - t_stay，真正可用于移动的时间。棱柱用各链 t_move 的中位数。",
        "t_commute": "相应交通网络上两锚点间的最短通勤时间。无路可达时记缺失。",
        "baseline": "实际路网最短通勤路线在 UTM 50N 上的连续缓冲区，固定半宽 500 m / 1000 m，等面积走廊逐人求半宽。空 PPA 的等面积走廊面积为零；无可用路线的走廊记为未覆盖，全样本保留。",
        "network_check": "按各链实际起终点及所有中间点顺序计算超级网络最短时间，在该链可移动时间上允许 60 秒容差。停车后可步行到终点，也可回同一停车场取车后继续。不可达记为未通过。点级路网指标按沿线采样并集和用户预算判定，不加 60 秒或 100 米容差。",
        "activity_constraints": "信令用各链已观测到的停留时长，按用户主导方式建图。不启用额外公交地铁混合换乘，不假设 POI 开放时段。",
        "bootstrap": "按用户整群重抽样 1000 次。点级指标里同一用户的多个点一起被抽中；链级指标每条链只计一次。",
        "containment_tolerance_m": PPA_TOL_M,
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    sum_path = os.path.join(OUT_DIR, "ppa_validation_summary.json")
    with open(sum_path, "w", encoding="utf-8") as f:
        json.dump(_json_safe(summary), f, ensure_ascii=False, indent=2)
    with open(os.path.join(OUT_DIR, "ppa_validation_metrics.csv"), "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["样本", "指标", "通过数", "总数", "用户数", "比例（%）", "95% CI 下限（%）", "95% CI 上限（%）"])
        for label, stats in [("全部有效样本", summary), ("历史同一批样本", paired)]:
            if not stats or not stats.get("n_valid_points"):
                continue
            for key, name in REPORT_METRICS.items():
                metric = stats[key]
                writer.writerow([label, name, metric["hits"], metric["n"], metric["n_users"],
                                 *[round(v * 100, 4) for v in (metric["rate"], *metric["ci95"])]])
    csv_path = os.path.join(OUT_DIR, "ppa_validation_triples.csv")
    cols = [
        "userId", "date", "chain_id", "x_index", "n_x_in_chain",
        "mode", "calc_mode", "direction", "poi_A", "poi_B", "poi_X", "poi_cat", "identifiable",
        "t_anchor_s", "t_stay_chain_s", "t_move_chain_s", "t_move_user_s", "t_commute_s",
        "elastic_user_s", "stay_s", "chain_network_time_s",
        "d_ax", "d_xb", "d_ab",
        "in_ppa", "in_ppa_notol", "in_ppa_network", "in_route500", "in_route1000", "in_route_equal",
        "chain_all_in_ppa", "chain_all_in_route500", "chain_all_in_route1000", "chain_all_in_route_equal",
        "chain_network_fits",
        "ppa_area_m2", "route500_area_m2", "route1000_area_m2", "route_equal_area_m2", "route_equal_width_m",
    ]
    with open(csv_path, "w", encoding="utf-8") as f:
        f.write(",".join(cols) + "\n")
        for t in triples:
            row = []
            for c in cols:
                v = t[c]
                if isinstance(v, bool):
                    row.append("1" if v else "0")
                elif v is None:
                    row.append("")
                elif isinstance(v, float):
                    row.append(f"{v:.6f}")
                else:
                    row.append(str(v))
            f.write(",".join(row) + "\n")
    print("wrote", sum_path, flush=True)
    print("wrote", csv_path, flush=True)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
