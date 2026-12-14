# -*- coding: utf-8 -*-
"""Same carbon pool: equal per-capita vs inverse-accessibility allocation."""
from __future__ import annotations

import json
import os

import numpy as np
import rasterio
from pyproj import Transformer
from transport_modes import TRANSPORT_PARAMETER_VERSION

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(BASE, "POI", "Nanjing", "Location-based", TRANSPORT_PARAMETER_VERSION, "resol_1000")
MIN_CB = os.path.join(
    BASE, "POI", "Nanjing", "CarbonBudget", TRANSPORT_PARAMETER_VERSION, "resol_1000", "all",
    "Min_W1_S1_E1_M1_t30_4cat_ud.npz",
)
POP_PATH = os.path.join(BASE, "Network", "Nanjing", "Nanjing_population.tif")
OUT_PATH = os.path.join(BASE, "POI", "Nanjing", "carbon_allocation_compare.json")

ACTIVITIES = (
    "medical", "work", "education", "transportation_station",
    "shopping", "catering", "recreation",
)
MODES = ("walk", "bus", "metro", "drive")
W_ACTIVITY = 1.0 / 7.0
W_MODE = 0.25
RCB_TONS_YEAR = 30_000_000.0
POOL_FACTOR = 0.1


def pop_weighted_gini(values, weights):
    values = np.asarray(values, dtype=np.float64)
    weights = np.asarray(weights, dtype=np.float64)
    mask = np.isfinite(values) & (values >= 0) & np.isfinite(weights) & (weights > 0)
    values, weights = values[mask], weights[mask]
    if len(values) < 2 or float(np.sum(weights)) <= 0:
        return None
    order = np.argsort(values)
    values, weights = values[order], weights[order]
    total_w = float(np.sum(weights))
    total_mass = float(np.sum(values * weights))
    cum_w = np.cumsum(weights) / total_w
    if total_mass < 1e-15:
        return 0.0
    cum_mass = np.cumsum(values * weights) / total_mass
    area = float(np.trapz(cum_mass, cum_w))
    return float(np.clip(1.0 - 2.0 * area, 0.0, 1.0))


def spearman(x, y):
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    if len(x) < 3 or float(np.std(x)) == 0.0 or float(np.std(y)) == 0.0:
        return None
    rx = np.argsort(np.argsort(x)).astype(np.float64)
    ry = np.argsort(np.argsort(y)).astype(np.float64)
    return float(np.corrcoef(rx, ry)[0, 1])


def quartile_shares(acc, alloc, pop):
    order = np.argsort(acc, kind="mergesort")
    acc, alloc, pop = acc[order], alloc[order], pop[order]
    total = float(np.sum(pop))
    cum = np.cumsum(pop) / total
    qid = np.minimum((cum * 4.0).astype(int), 3)
    pool = float(np.sum(pop * alloc))
    labels = ("lowest", "lower_mid", "upper_mid", "highest")
    out = []
    for i, label in enumerate(labels):
        sel = qid == i
        p = float(np.sum(pop[sel]))
        mass = float(np.sum(pop[sel] * alloc[sel])) if p else 0.0
        out.append({
            "accessibility_quartile": i + 1,
            "accessibility_group": label,
            "population": p,
            "population_share": p / total if total else None,
            "pool_g_per_day": mass,
            "pool_share": mass / pool if pool else None,
            "mean_per_capita_g": mass / p if p else None,
            "mean_accessibility": float(np.sum(pop[sel] * acc[sel]) / p) if p else None,
        })
    return out


def main():
    coords = None
    total_acc = None
    for activity in ACTIVITIES:
        activity_acc = None
        for mode in MODES:
            path = os.path.join(CACHE, f"{activity}_all_t30_{mode}.npz")
            data = np.load(path, allow_pickle=True)
            ai = np.asarray(data["ai"], dtype=np.float64)
            demand = np.asarray(data["demand_coords"], dtype=np.float64)
            if coords is None:
                coords = demand
                total_acc = np.zeros(len(coords), dtype=np.float64)
            elif demand.shape != coords.shape or not np.allclose(demand, coords, rtol=1e-5, atol=1e-5):
                raise RuntimeError(f"grid mismatch: {path}")
            if activity_acc is None:
                activity_acc = np.zeros(len(coords), dtype=np.float64)
            activity_acc += W_MODE * ai
        total_acc += W_ACTIVITY * activity_acc

    with rasterio.open(POP_PATH) as src:
        if src.crs and src.crs.to_epsg() not in (4326, None):
            transformer = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
            xs, ys = transformer.transform(coords[:, 0], coords[:, 1])
        else:
            xs, ys = coords[:, 0], coords[:, 1]
        pop = np.zeros(len(coords), dtype=np.float64)
        nodata = src.nodata
        for i, sample in enumerate(src.sample(list(zip(xs, ys)))):
            val = float(sample[0])
            if nodata is not None and val == nodata:
                continue
            if np.isfinite(val) and 0 < val < 1e12:
                pop[i] = val

    pool_tons = RCB_TONS_YEAR * POOL_FACTOR
    pool_g = pool_tons * 1e6 / 365.0
    valid = np.isfinite(total_acc) & (total_acc > 0)
    people = valid & (pop > 0)
    from CalculateDistance import allocate_capped_inverse_icb
    icb, alloc_info = allocate_capped_inverse_icb(pop, total_acc, pool_g)
    icb = np.where(np.isfinite(icb), icb, 0.0)
    p_total = float(np.sum(pop[valid]))
    epc_value = pool_g / p_total if p_total > 0 else 0.0
    epc = np.zeros(len(coords), dtype=np.float64)
    epc[valid] = epc_value

    acc_p = total_acc[people]
    pop_p = pop[people]
    icb_p = icb[people]
    epc_p = epc[people]
    icb_pool = float(np.sum(pop_p * icb_p))
    epc_pool = float(np.sum(pop_p * epc_p))

    icb_q = quartile_shares(acc_p, icb_p, pop_p)
    epc_q = quartile_shares(acc_p, epc_p, pop_p)
    q1_ratio = (icb_q[0]["mean_per_capita_g"] / epc_value) if epc_value else None
    q4_ratio = (icb_q[3]["mean_per_capita_g"] / epc_value) if epc_value else None

    min_compare = None
    if os.path.isfile(MIN_CB):
        packed = np.load(MIN_CB, allow_pickle=True)
        min_coords = np.asarray(packed["coords"], dtype=np.float64)
        min_values = np.asarray(packed["values"], dtype=np.float64)
        if min_coords.shape == coords.shape and np.allclose(min_coords, coords, rtol=1e-5, atol=1e-5):
            finite_min = people & np.isfinite(min_values) & (min_values > 0)
            if int(np.sum(finite_min)) > 0:
                min_compare = {
                    "n_cells": int(np.sum(finite_min)),
                    "population": float(np.sum(pop[finite_min])),
                    "min_cb_median_g": float(np.median(min_values[finite_min])),
                    "min_cb_mean_g": float(np.average(min_values[finite_min], weights=pop[finite_min])),
                    "share_meeting_standard_equal_per_capita": float(
                        np.sum(pop[finite_min] * (epc[finite_min] >= min_values[finite_min]))
                        / np.sum(pop[finite_min])
                    ),
                    "share_meeting_standard_inverse": float(
                        np.sum(pop[finite_min] * (icb[finite_min] >= min_values[finite_min]))
                        / np.sum(pop[finite_min])
                    ),
                }

    result = {
        "pool": {
            "regional_target_tons_per_year": RCB_TONS_YEAR,
            "transport_share": POOL_FACTOR,
            "pool_tons_per_year": pool_tons,
            "pool_g_per_day": pool_g,
            "travel_time_min": 30,
            "activity_weights": "seven activities, 1/7 each",
            "mode_weights": "walk/bus/metro/drive, 0.25 each",
        },
        "cells_with_accessibility": int(np.sum(valid)),
        "cells_with_population": int(np.sum(people)),
        "population_in_valid_cells": p_total,
        "equal_per_capita_g": epc_value,
        "allocated_g_per_day": {"equal_per_capita": epc_pool, "inverse_accessibility": icb_pool},
        "accessibility_pop_weighted_gini": pop_weighted_gini(acc_p, pop_p),
        "per_capita_budget_pop_weighted_gini": {
            "equal_per_capita": pop_weighted_gini(epc_p, pop_p),
            "inverse_accessibility": pop_weighted_gini(icb_p, pop_p),
        },
        "spearman_with_accessibility": {
            "equal_per_capita": None if float(np.std(epc_p)) < 1e-6 else spearman(acc_p, epc_p),
            "inverse_accessibility": spearman(acc_p, icb_p),
        },
        "accessibility_quartile_equal_per_capita": epc_q,
        "accessibility_quartile_inverse": icb_q,
        "inverse_over_equal_per_capita": {
            "lowest_accessibility_quartile": q1_ratio,
            "highest_accessibility_quartile": q4_ratio,
        },
        "minimum_carbon_budget": min_compare,
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
