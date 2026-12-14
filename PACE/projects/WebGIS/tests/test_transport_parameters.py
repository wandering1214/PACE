"""Regression checks for the speeds and operational CO₂ factors in PACE Table 2."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import ActivityTravelSimulation as simulation
import AccessibilityAnalysis as accessibility
import daily_activity_range as daily
import fairness_analysis as equity
import ppa_signaling_validation as validation
import travel_recommendation as recommendations
from CalculateDistance import CarbonBudgetCalculator
from carbon_budget import CARBON_ALPHA_G_PER_KM
from transport_modes import TRANSPORT_PARAMETER_VERSION, carbon_calculator_mode_config, speed_kmh


class Table2ParametersTest(unittest.TestCase):
    def test_modes_aliases_and_unit_conversion(self):
        config = carbon_calculator_mode_config()
        for canonical, local, alias, kmh, grams in [
            ("walk", "walk", "foot", 5.04, 0), ("bike", "bike", "bike", 10, 0),
            ("bus", "bus", "bus", 17, 62.2), ("metro", "metro", "subway", 38.5, 33.2),
            ("drive", "car", "private_car", 36, 117),
        ]:
            with self.subTest(mode=canonical):
                self.assertEqual(speed_kmh(alias), kmh)
                self.assertEqual(validation.MODE_SPEED_KMH[canonical], kmh)
                self.assertEqual(accessibility.CarbonBudgetParams().mode_speeds[canonical], kmh)
                self.assertEqual(config[local]["speed"], kmh)
                self.assertAlmostEqual(config[local]["emission_factor"] * 1000, grams)
                self.assertEqual(CARBON_ALPHA_G_PER_KM[alias], grams)
                self.assertAlmostEqual(equity.normalize_equity_travel_params(30, alias)[2], kmh * 500)
        self.assertEqual(CARBON_ALPHA_G_PER_KM["ebike"], 26)

    def test_shared_od_minimum_selects_cleanest_feasible_mode(self):
        calc = CarbonBudgetCalculator
        config = carbon_calculator_mode_config()
        plan = calc._min_cb_mode_plan(30, config, False)
        distances = np.array([5000, 8000, 19000, 20000])
        observed = calc._assign_min_cb_from_total_d(distances, np.ones(4, dtype=bool), plan)
        np.testing.assert_allclose(observed, [0, 8 * 33.2, 19 * 33.2, np.nan])
        self.assertGreaterEqual(calc._min_cb_drive_dijk_cutoff_m(plan), 19250)
        road_only = calc._min_cb_mode_plan(30, config, True)
        observed = calc._assign_min_cb_from_total_d(distances, np.ones(4, dtype=bool), road_only)
        np.testing.assert_allclose(observed, [0, 8 * 117, np.nan, np.nan])

    def test_transit_access_uses_walking_speed_and_zero_emissions(self):
        # Equal longitude intervals on the equator have equal lengths. The provider
        # reports 10 km total, with one tenth on foot and nine tenths by metro.
        points = [[0, 0], [0, .009], [0, .09]]
        parts = [{"type": "walk", "geometry": "transit_access", "coords": points[:2]},
                 {"type": "metro", "geometry": "transit_ride", "coords": points[1:]}]
        response = dict(distance_m=10000, route_parts=parts, route_coords=points, uses_transit_line=True)
        scheme = simulation._scheme_for_transport_mode("subway")
        with patch.object(recommendations, "has_online_routing_key", return_value=True), \
             patch.object(recommendations, "plan_online_route", return_value=response), \
             patch.object(recommendations, "_LEG_PLAN_CACHE", recommendations._LRULegPlanCache(1)):
            leg = recommendations._build_route_plan((0, 0), (.09, 0), scheme, 10000)
        minutes = 60 * (1 / 5.04 + 9 / 38.5)
        self.assertEqual(leg["time_min"], round(minutes, 1))
        self.assertEqual(leg["carbon_g"], 298.8)
        self.assertEqual(daily._format_route_plan_result(response, "metro")["duration_min"], round(minutes, 2))

    def test_walk_fallback_keeps_zero_in_activity_total(self):
        walk = dict(mode="foot", walk_fallback=True, distance_km=1, distance_m=1000,
                    time_min=11.9, carbon_g=0, alpha_g_per_km=0)
        stops = [dict(lat=32, lng=118), dict(lat=32.01, lng=118, mode="metro")]
        with patch("online_routing.has_online_routing_key", return_value=True), \
             patch.object(simulation, "_resolve_leg_plan", return_value=(walk, None)):
            result = simulation.run_personal_activity_carbon(stops=stops)
        self.assertTrue(result["success"])
        self.assertEqual(result["total_carbon_g"], 0)

    def test_old_accessibility_cache_is_not_loaded(self):
        with tempfile.TemporaryDirectory() as folder:
            poi_dir = Path(folder) / "POI" / "Nanjing" / "Location-based"
            old_dir = poi_dir / "resol_1000"
            old_dir.mkdir(parents=True)
            old = old_dir / "work_all_t30_metro.npz"
            coords = np.array([[118., 32.]])
            np.savez(old, demand_coords=coords, ai=[12345.])
            calc = accessibility.NanjingAccessibilityCalculator.__new__(accessibility.NanjingAccessibilityCalculator)
            calc.city = "南京"
            args = dict(activity="work", demand_coords=coords, travel_time_min=30,
                        transport_mode="metro", resolution=equity.DEFAULT_RESOLUTION)
            with patch.object(accessibility, "__file__", str(Path(folder) / "AccessibilityAnalysis.py")):
                self.assertIsNone(calc._load_cached_activity(**args))
                self.assertIsNone(equity.find_poi_file(poi_dir, "work"))
                calc._save_cached_activity(ai=np.array([1.]), **args)
                np.testing.assert_equal(calc._load_cached_activity(**args), [1.])
                self.assertIn(TRANSPORT_PARAMETER_VERSION, equity.find_poi_file(poi_dir, "work").parts)
            self.assertTrue(old.is_file())
