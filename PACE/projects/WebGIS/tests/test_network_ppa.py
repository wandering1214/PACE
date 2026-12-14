"""Regression cases for directed, two-anchor personal activity spaces."""
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import networkx as nx
import numpy as np
import pandas as pd
from shapely.geometry import LineString, Point, Polygon, shape
from sklearn.neighbors import BallTree

from example_ppa import make_example
import PersonalAccessibility as personal
import daily_activity_range as daily
import ppa_signaling_validation as validation
from network_ppa import DirectedParkedTrips, ParkedWalk, TravelNetwork, _travel_matrix, anchored_ppa
from transport_modes import haversine_m, speed_ms


class NetworkPPATest(unittest.TestCase):
    def setUp(self):
        self.calc, self.graph, self.points = make_example()

    def ppa(self, seconds, o='O', d='D', mode='walk'):
        return anchored_ppa(self.calc, self.points[o], self.points[d], mode, seconds / 60)

    def test_direction_detours_parallel_edges_and_equality(self):
        for seconds in (30, 35.9, 36):
            prism = self.ppa(seconds)['prism']
            for node, pt in self.points.items():
                with self.subTest(seconds=seconds, node=node):
                    try:
                        length = (nx.shortest_path_length(self.graph, 'O', node, weight='length')
                                  + nx.shortest_path_length(self.graph, node, 'D', weight='length'))
                    except nx.NetworkXNoPath:
                        length = np.inf
                    actual = prism.poi_travel_seconds([[pt.x, pt.y]])[0]
                    self.assertEqual(actual <= seconds + 1e-7, length / speed_ms('walk') <= seconds + 1e-7)
        self.assertIsNone(self.ppa(29.9)['polygon'])
        self.assertIsNone(self.ppa(1000, o='D', d='O')['polygon'])
        self.assertEqual(self.ppa(0, o='O', d='O')['reachable_node_count'], 1)

    def test_off_network_connectors_count_on_both_legs(self):
        # X is just on the time boundary. An off-road POI snapped to X costs extra.
        result = self.ppa(36)
        x = self.points['X']
        self.assertGreater(result['prism'].poi_travel_seconds([[x.x, x.y + 0.000001]])[0], 36)
        o, d = self.points['O'], self.points['D']
        shifted = anchored_ppa(self.calc, Point(o.x - 0.000001, o.y), d, 'walk', 30/60)
        self.assertIsNone(shifted['polygon'])

    def test_geofabrik_direction_and_pedestrian_override(self):
        graph = nx.MultiDiGraph()
        graph.add_edge(0, 1, length=10, oneway='B')
        graph.add_edge(0, 1, length=12, oneway='B')
        graph.add_edge(1, 2, length=11, oneway='T')
        graph.add_edge(2, 3, length=12, oneway='F', **{'oneway:foot': 'yes'})
        car = _travel_matrix(graph, range(4), 'length', 1, 'car').toarray()
        walk = _travel_matrix(graph, range(4), 'length', 1, 'walk').toarray()
        self.assertEqual((car[0,1], car[1,0], car[1,2], car[2,1]), (10,10,0,11))
        self.assertEqual((walk[1,2], walk[2,1], walk[3,2]), (11,11,0))

    def test_bus_metro_transfer_is_opt_in_and_respects_direction(self):
        for mode, a, b in [('bus','O','A'), ('metro','A','D')]:
            graph = nx.DiGraph()
            graph.add_edge(a, b, weight=speed_ms(mode))
            self.calc.transit_networks[mode] = SimpleNamespace(
                graph=graph, stop_lonlat={k:(self.points[k].x,self.points[k].y) for k in (a,b)})
        o, d = self.points['O'], self.points['D']
        self.assertIsNone(anchored_ppa(self.calc,o,d,'bus',2/60)['polygon'])
        mixed = anchored_ppa(self.calc,o,d,'bus',2/60,allow_transfers=True)
        self.assertAlmostEqual(mixed['network_direct_min'] * 60,2)
        self.assertIsNone(anchored_ppa(self.calc,d,o,'bus',2/60,allow_transfers=True)['polygon'])

    def test_car_must_return_to_the_same_public_parking_facility(self):
        walk = self.graph
        walk.remove_edges_from(list(walk.edges(keys=True)))
        for park in ('A','B'):
            for a,b in [(park,'X'),('X',park)]:
                walk.add_edge(a,b,length=6*speed_ms('walk'))
        drive = nx.DiGraph()
        drive.add_nodes_from(walk.nodes(data=True))
        for a,b,s in [('O','D',20),('O','A',3),('A','D',90),('O','B',90),('B','D',3)]:
            drive.add_edge(a,b,length=s*speed_ms('car'))
        self.calc.networks['drive'] = drive
        self.calc.mode_config['car'] = {'network':'drive'}
        ix = self.calc._ensure_graph_spatial_index('foot')
        self.calc._ensure_graph_spatial_index = {'foot':ix, 'drive':dict(ix)}.__getitem__
        coords = np.array([(self.points[p].x,self.points[p].y) for p in ('A','B','O')])
        sites = pd.DataFrame({'类别':['交通设施服务;停车场;公共停车场']*2+['交通设施服务;停车场;专用停车场']})
        self.calc.poi_trees['transportation_station'] = (None,coords,sites)
        xy = [[self.points['X'].x,self.points['X'].y]]
        result = self.ppa(120,mode='car')
        # Only isolated parking access and dead ends fit. The cleaned surface
        # can be empty while the parked walking state still admits a visit.
        self.assertTrue(result['polygon'].is_empty)
        bounds = personal._build_ppa_bounds([], self.points['O'], result, 0, speed_ms('walk'))
        self.assertIsNone(bounds['geometry'])
        self.assertEqual(bounds['polygon'], [])
        names = {p['name'] for p in personal._get_pois_in_polygon(
            self.calc, 'shopping', result['polygon'], prism=result['prism'])}
        self.assertIn('X', names)
        self.assertEqual(result['parking_states_evaluated'],2)
        self.assertAlmostEqual(result['prism'].poi_travel_seconds(xy)[0],105)
        ordered = [(self.points[k].x, self.points[k].y) for k in ('O','X','A','D')]
        self.assertAlmostEqual(validation._ordered_chain_seconds(self.calc, 'car', ordered), 105)
        # A gives (9,96), B gives (96,9). The mixed (9,9) is impossible.
        self.assertFalse(result['prism'].fits_window(xy,0,2,10/60,[(.8,1.2)])[0])
        self.assertTrue(result['prism'].fits_window(xy,0,2,10/60,[(0,1)])[0])

    def test_visit_window_full_stay_waiting_and_overnight(self):
        windows = daily._visit_windows({'park':[1320,360]}, ['park'])
        self.assertEqual(windows['park'], [(0,360),(1320,1440)])
        with self.assertRaises(ValueError):
            daily._visit_windows({'park':[700,700]}, ['park'])
        p = self.ppa(36)['prism']
        x = [[self.points['X'].x,self.points['X'].y]]
        # 18 seconds to X, 18 onward. Window opens 30 seconds after departure.
        self.assertTrue(p.fits_window(x,480,481,.2,[(480.5,480.7)])[0])
        self.assertFalse(p.fits_window(x,480,481,.21,[(480.5,480.7)])[0])

    def test_sample_after_a_ride_can_visit_then_rejoin_downstream(self):
        self.graph.remove_edges_from(list(self.graph.edges(keys=True)))
        for u,v,seconds in [('O','A',5),('B','D',50),('B','X',12),('X','Y',25),
                            ('Y','D',15),('R','F',1),('F','D',23)]:
            self.graph.add_edge(u,v,length=seconds*speed_ms('walk'))
        line = nx.DiGraph()
        line.add_edge('A','B',weight=72*speed_ms('metro'))  # 72 s, with samples inside the ride
        line.add_edge('A','R',weight=100*speed_ms('metro'))
        self.calc.transit_networks['metro'] = SimpleNamespace(
            graph=line, stop_lonlat={k:self.points[k].coords[0] for k in line})
        result = self.ppa(129, mode='metro')
        samples = result['route_samples']
        self.assertIn(200., [s['distance_m'] for s in samples])
        self.assertEqual(samples[0]['distance_m'],0)
        self.assertEqual(samples[-1]['distance_m'],round(result['network_distance_m'],2))
        self.assertGreater(samples[-1]['elapsed_s'],samples[1]['elapsed_s'])
        self.assertFalse(nx.has_path(self.graph,'X','B'))
        x = [self.points['X'].coords[0]]
        self.assertAlmostEqual(result['prism'].poi_travel_seconds(x)[0],129)
        self.assertFalse(self.ppa(128.9,mode='metro')['prism'].poi_travel_seconds(x)[0] <= 128.9)
        # F is within the global budget via an unrelated ride to R, but is not
        # walkable from any sample on the selected O-A-B-D reference itinerary.
        self.assertTrue(np.isinf(result['prism'].poi_travel_seconds([self.points['F'].coords[0]])[0]))

    def test_park_visit_and_walk_directly_to_destination(self):
        self.graph.remove_edges_from(list(self.graph.edges(keys=True)))
        self.graph.add_edge('A','X',length=6*speed_ms('walk'))
        self.graph.add_edge('X','D',length=8*speed_ms('walk'))
        drive = nx.DiGraph()
        drive.add_nodes_from(self.graph.nodes(data=True))
        for a,b,s in [('O','D',30),('O','A',5),('A','D',40)]:
            drive.add_edge(a,b,length=s*speed_ms('car'))
        self.calc.networks['drive'] = drive
        self.calc.mode_config['car'] = {'network':'drive'}
        self.calc.poi_trees['transportation_station'] = (None,np.array([self.points['A'].coords[0]]),
                                                 pd.DataFrame({'类别':['交通设施服务;停车场;公共停车场']}))
        result = self.ppa(19,mode='car')
        x = [self.points['X'].coords[0]]
        self.assertEqual(result['route_samples'][0]['feasible_parking_sites'], 1)
        self.assertEqual(result['prism'].poi_travel_seconds(x)[0],19)
        self.assertTrue(result['prism'].fits_window(x,0,24/60,5/60,[(0,24/60)])[0])
        self.assertFalse(nx.has_path(self.graph,'X','A'))
        self.assertEqual(validation._ordered_chain_seconds(
            self.calc,'car',[self.points[k].coords[0] for k in ('O','X','D')]),19)

    def test_ordered_car_chain_can_repark_without_moving_the_parked_car(self):
        ids = list(self.graph)
        index = self.calc._ensure_graph_spatial_index('foot')
        drive, walk = nx.DiGraph(), nx.DiGraph()
        for a, b, seconds in [('O','A',1), ('A','B',2), ('B','D',1)]:
            drive.add_edge(a,b,length=seconds)
        for a, b, seconds in [('A','X',3), ('B','Y',4)]:
            walk.add_edge(a,b,length=seconds)
            walk.add_edge(b,a,length=seconds)
        nets = {}
        for mode, graph in [('car',drive),('walk',walk)]:
            mat = _travel_matrix(graph, ids, 'length', 1.)
            nets[mode] = TravelNetwork(index, mat, mat.T.tocsr(), index['node_coords'])
        parks = np.array([ids.index('A'), ids.index('B')])
        links = None, parks, parks, np.zeros(2)
        with patch('network_ppa._mode_network', side_effect=lambda calc, mode: nets[mode]), \
             patch('network_ppa._parking_links', return_value=links):
            forward = [(self.points[k].x, self.points[k].y) for k in ('O','X','Y','D')]
            self.assertEqual(validation._ordered_chain_seconds(self.calc, 'car', forward), 18)
            self.assertTrue(np.isinf(validation._ordered_chain_seconds(self.calc, 'car',
                               [forward[0], forward[2], forward[1], forward[3]])))

    def test_all_parking_states_against_enumeration(self):
        size = 21
        hubs = np.array([*range(size), 0])
        before = (np.arange(len(hubs)) * 7) % 34
        after = (np.arange(len(hubs)) * 11 + 9) % 46
        nodes = np.array([0, 3, 12, 20, 0, 10])
        offsets = np.array([0., 8., 1., 7., 3., 2.])
        for symmetric in (True, False):
            graph = nx.DiGraph()
            for i in range(size - 1):
                graph.add_edge(i, i + 1, length=3)
                graph.add_edge(i + 1, i, length=3 if symmetric else 6)
            mx = _travel_matrix(graph, range(size), 'length', 1)
            net = TravelNetwork({'node_coords': range(size)}, mx, mx.T.tocsr(), None)
            parked = (ParkedWalk(mx, hubs, before, after) if symmetric
                      else DirectedParkedTrips(net, hubs, before, after))
            distances = np.asarray(nx.floyd_warshall_numpy(graph, nodelist=range(size), weight='length'))
            outward = before[:, None] + distances[hubs]
            inward = after[:, None] + distances[:, hubs].T
            expected = (outward + inward).min(axis=0)
            np.testing.assert_allclose(parked.via_seconds(130), expected)
            for start, end, stay, windows in [(0, 1, .2, [(0, 1)]), (480, 481.5, .5, [(480.2, 480.7)]),
                                              (0, 1, .3, [(.6, .8), (0, .4)])]:
                feasible = np.zeros(len(nodes), dtype=bool)
                for opening, closing in windows:
                    arrive = np.maximum(start * 60 + outward[:, nodes] + offsets, opening * 60)
                    depart = np.minimum(end * 60 - inward[:, nodes] - offsets, closing * 60)
                    feasible |= (arrive + stay * 60 <= depart + 1e-7).any(axis=0)
                np.testing.assert_array_equal(parked.fits_window(nodes, offsets, start, end, stay, windows),
                                              feasible)

    def test_transit_uses_directed_ride_and_walking_access(self):
        tn = nx.DiGraph()
        tn.add_edge('s', 't', weight=4 * speed_ms('metro'))
        self.calc.transit_networks['metro'] = SimpleNamespace(
            graph=tn, stop_lonlat={s:(self.points[n].x,self.points[n].y) for s,n in [('s','A'),('t','B')]}
        )
        self.assertAlmostEqual(self.ppa(24,mode='metro')['network_direct_min'] * 60,24)
        self.assertIsNone(self.ppa(1000, o='D', d='O',mode='metro')['polygon'])

    def test_personal_markers_and_scores_use_the_same_prism(self):
        payload = dict(locations=[{'type':kind,'lat':self.points[n].y,'lng':self.points[n].x}
                                  for kind,n in [('home','O'),('work','D')]],
                       travel_time=1, stay_time_min=0.4, commute_mode='foot', trip_counts={'shopping':1})
        with patch.object(personal, '_get_calculator', return_value=self.calc):
            result = personal.calculate_personal_accessibility(payload)
            self.assertTrue(result['success'],result)
            self.assertEqual({p['name'] for p in result['accessible_pois']}, {'X','Y'})
            self.assertEqual(result['accessibility_details']['shopping']['poi_count'], 2)
            empty = personal.calculate_personal_accessibility({**payload,'stay_time_min':0.6})
            self.assertEqual(empty['activity_space_count'],0)
            self.assertFalse(empty['accessible_pois'])

    def test_daily_dwell_by_type_and_display_route_independence(self):
        o, d = self.points['O'], self.points['D']
        gap = dict(from_activity={'name':'A'},to_activity={'name':'B'},gap_minutes=1,
                   origin_lng=o.x,origin_lat=o.y,dest_lng=d.x,dest_lat=d.y)
        plan = dict(duration_min=90,route_coords=[[o.y,o.x],[d.y,d.x]])
        stays = {'convenience':0.4,'shopping_mall':0.45}
        with patch.object(daily, '_plan_gap_commute_route', return_value=plan) as navigation:
            result = daily._compute_single_gap_ppa(self.calc,gap,'walk',list(stays),poi_activity_times=stays)
        navigation.assert_not_called()
        bounds = result['activity_bounds']
        self.assertEqual(bounds['method'],'route_sample_union_ppa')
        self.assertEqual(bounds['sample_count'],len(bounds['route_samples']))
        self.assertEqual(bounds['sample_interval_m'],200)
        self.assertEqual(result['route_source'], 'ppa_supernetwork')
        self.assertEqual(bounds['commute_route'], [[self.points[n].y, self.points[n].x] for n in ('O','A','B','D')])
        self.assertTrue(shape(bounds['geometry']).covers(LineString([p[::-1] for p in bounds['commute_route']])))
        self.assertEqual(result['commute_dist_m'], round(30 * speed_ms('walk')))
        self.assertTrue(result['valid'],result)
        self.assertAlmostEqual(result['commute_time_min'],0.5)
        scores=result['category_scores']
        self.assertEqual({p['name'] for p in scores['convenience']['pois']},{'X','Y'})
        self.assertEqual(scores['shopping_mall']['pois'],[])
        markers=daily._scored_pois_by_type([{**result,'activity_space_index':1}],list(stays))
        self.assertEqual({p['name'] for p in markers['convenience']},{'X','Y'})
        self.assertEqual(markers['shopping_mall'],[])

    def test_daily_activity_window_uses_actual_gap_clock_and_whole_stay(self):
        o, d = self.points['O'], self.points['D']
        gap = dict(from_activity={'name':'A', '_end_minutes':480}, to_activity={'name':'B'},
                   gap_minutes=1, origin_lng=o.x, origin_lat=o.y, dest_lng=d.x, dest_lat=d.y)
        stays = {'convenience': .2, 'shopping_mall': .2}
        windows = {'convenience': [(480.4, 480.6)], 'shopping_mall': [(480.5, 480.6)]}
        plan = dict(duration_min=.5, route_coords=[[o.y,o.x],[d.y,d.x]])
        with patch.object(daily, '_plan_gap_commute_route', return_value=plan):
            result = daily._compute_single_gap_ppa(self.calc, gap, 'walk', list(stays),
                                                   poi_activity_times=stays, visit_windows=windows)
        self.assertEqual(result['category_scores']['convenience']['poi_count'], 2)
        self.assertEqual(result['category_scores']['shopping_mall']['poi_count'], 0)
        self.assertEqual(result['activity_bounds']['accessible_location_count'], 2)

    def test_empty_prism_retains_observations_in_validation(self):
        start = datetime(2025, 1, 1, 8, 0)
        diary = []
        for key, kind, arrive, leave in [('O','home',0,0), ('X','shop',3,303), ('D','work',310,600)]:
            pt = self.points[key]
            diary.append(dict(poi=kind, lon=pt.x, lat=pt.y, arrive=start+timedelta(seconds=arrive),
                              leave=start+timedelta(seconds=leave)))
        with patch('city_engine.get_shared_calculator', return_value=self.calc), \
             patch('transport_modes.get_route_geometry_coords', return_value=None), \
             patch.object(validation, '_load_checkpoint', return_value=(set(), [], 0, 0, 0)), \
             patch.object(validation, '_append_checkpoint'), patch.object(validation, 'MIN_SEP_M', 0):
            rows, users, nonempty, failures = validation.build_user_ppas({('u', '2025-01-01'): diary})
        self.assertEqual((len(rows), users, nonempty, failures), (1, 1, 0, 0))
        self.assertFalse(rows[0]['in_ppa_network'])
        self.assertFalse(rows[0]['in_ppa'])


class StreetEnvelopeTest(unittest.TestCase):
    def setUp(self):
        self.xy = np.array([(118,32), (118,32.002), (118.002,32.002),
                            (118.002,32), (118.004,32.002)])
        self.walk = nx.DiGraph()
        for i, (lon, lat) in enumerate(self.xy):
            self.walk.add_node(i, x=lon, y=lat)
        index = dict(node_ids=list(self.walk), node_coords=self.xy,
                     node_tree_hav=BallTree(np.radians(self.xy[:, ::-1]), metric='haversine'))
        self.calc = SimpleNamespace(networks={'foot':self.walk}, mode_config={'walk':{'network':'foot'}},
                                    transit_networks={}, network_trees={}, poi_trees={},
                                    _ensure_graph_spatial_index=lambda _:index)

    def street(self, u, v, seconds):
        self.walk.add_edge(u, v, length=seconds*speed_ms('walk'))

    def test_crossing_street_block_rings_keep_both_areas_and_the_open_notch(self):
        from shapely import union_all
        from ppa_geometry import _street_blocks

        outer = [(0,0), (8,0), (8,8), (6,8), (6,3), (2,3), (2,8), (0,8)]
        inner = [(1,1), (7,1), (7,7), (1,7)]
        xy = np.array(outer + inner)
        # A street joins the rings at nodes 0 and 8. The inner ring crosses
        # the notch in the outer one at positions without network junctions.
        u = np.array([0,1,2,3,4,5,6,7, 8,9,10,11, 0])
        v = np.array([1,2,3,4,5,6,7,0, 9,10,11,8, 8])
        blocks = union_all(_street_blocks(xy, u, v))
        self.assertTrue(blocks.is_valid)
        self.assertTrue(blocks.equals(Polygon(outer).union(Polygon(inner))))
        self.assertFalse(blocks.covers(Point(4, 7.5)))

    def test_union_of_two_open_local_regions_does_not_fill_a_block(self):
        from ppa_geometry import LocalStreetRegions
        for u, v in [(0, 1), (1, 2), (2, 3), (3, 0)]:
            self.street(u, v, 1)
            self.street(v, u, 1)
        matrix = _travel_matrix(self.walk, range(4), 'length', speed_ms('walk'))
        regions = LocalStreetRegions(matrix, np.arange(4))
        onward = np.zeros(4)
        # Each local search reaches two sides of the same square.
        regions.add(np.array([0., 0., 0., np.inf]), onward, 1.)
        regions.add(np.array([0., np.inf, 0., 0.]), onward, 1.)
        self.assertEqual(len(regions.blocks(self.xy)), 0)
        regions.add(np.zeros(4), onward, 1.)
        self.assertTrue(regions.blocks(self.xy)[0].covers(Point(118.001, 32.001)))

    def test_distance_marks_inside_one_long_edge_and_cap(self):
        for length, count in [(1000.,6),(80000.,300)]:
            self.walk.add_edge(0,1,length=length)
            self.calc._ensure_graph_spatial_index('foot').pop('ppa_supernetworks',None)
            result = anchored_ppa(self.calc,Point(self.xy[0]),Point(self.xy[1]),'walk',
                                  length / speed_ms('walk') / 60 + 1)
            samples = result['route_samples']
            self.assertEqual(len(samples),count)
            self.assertEqual(samples[-1]['distance_m'],length)
            if length == 1000:
                self.assertEqual([s['distance_m'] for s in samples],[0,200,400,600,800,1000])
                expected = [round(m / speed_ms('walk'), 3) for m in range(0, 1001, 200)]
                self.assertEqual([s['elapsed_s'] for s in samples], expected)

    def test_two_anchors_and_an_intermediate_stop_inside_one_directed_street(self):
        from network_ppa import unrestricted_reference
        self.street(0, 1, 100)
        origin, mid, dest = [self.xy[0] + f*(self.xy[1]-self.xy[0]) for f in (.25,.5,.75)]
        exact = anchored_ppa(self.calc,Point(origin),Point(dest),'walk',50/60)
        self.assertAlmostEqual(exact['network_direct_min']*60,50)
        self.assertAlmostEqual(exact['network_distance_m'],50*speed_ms('walk'))
        self.assertTrue(exact['polygon'].covers(LineString([origin,dest])))
        self.assertEqual(exact['reachable_node_count'],0)  # only temporary access points fit
        reference = unrestricted_reference(self.calc,origin,dest,'walk')
        self.assertEqual(exact['route_coords'],reference['route_coords'])
        self.assertAlmostEqual(exact['prism'].poi_travel_seconds([mid])[0],50)
        self.assertTrue(exact['prism'].fits_window([mid],0,1,10/60,[(0,1)])[0])
        self.assertTrue(np.isinf(exact['prism'].poi_travel_seconds([self.xy[0]])[0]))
        self.assertAlmostEqual(validation._ordered_chain_seconds(self.calc,'walk',[origin,mid,mid,dest]),50)
        self.assertIsNone(anchored_ppa(self.calc,Point(origin),Point(dest),'walk',49.9/60)['polygon'])
        self.assertEqual(unrestricted_reference(self.calc,dest,origin,'walk'),{})
        self.assertEqual(self.walk.number_of_edges(),1)
        self.assertEqual(self.walk.number_of_nodes(),len(self.xy))

    def test_segmentation_preserves_asymmetric_cost_and_charges_both_access_legs(self):
        self.street(0,1,100)
        self.street(1,0,160)
        a = self.xy[0] + .2*(self.xy[1]-self.xy[0]) + [0.00001,0]
        b = self.xy[0] + .8*(self.xy[1]-self.xy[0]) + [0.00002,0]
        access = sum(haversine_m(*pt,self.xy[0,0],pt[1]) for pt in (a,b))
        for start,end,street_seconds in [(a,b,60),(b,a,96)]:
            result = anchored_ppa(self.calc,Point(start),Point(end),'walk',3)
            self.assertAlmostEqual(result['network_direct_min']*60,street_seconds + access/speed_ms('walk'))
            self.assertEqual([p['geometry'] for p in result['route_parts']], ['anchor_access','road','anchor_access'])
            self.assertAlmostEqual(result['network_distance_m'],street_seconds*speed_ms('walk')+access)

    def test_crossing_streets_without_a_shared_node_stay_disconnected(self):
        from network_ppa import unrestricted_reference
        self.street(0,2,100)
        self.street(1,3,100)
        origin = .75*self.xy[0] + .25*self.xy[2]
        destination = .25*self.xy[1] + .75*self.xy[3]
        self.assertEqual(unrestricted_reference(self.calc,origin,destination,'walk'),{})

    def test_open_bends_partial_streets_and_off_network_anchors(self):
        for u,v in [(0,1),(1,2),(2,3)]:
            self.street(u,v,10)
        self.street(2,4,80)
        self.street(4,2,80)
        origin = Point(117.99997, 32)
        dest = Point(118.00203, 32)
        access = haversine_m(origin.x,origin.y,*self.xy[0]) + haversine_m(*self.xy[3],dest.x,dest.y)
        direct = 30 + access/speed_ms('walk')
        for slack in (0, 20):
            result = anchored_ppa(self.calc, origin, dest, 'walk', (direct+slack)/60)
            poly = result['polygon']
            route = LineString([p[::-1] for p in result['route_coords']])
            self.assertTrue(poly.is_valid and poly.covers(route))
            self.assertTrue(poly.covers(origin) and poly.covers(dest))
            self.assertFalse(poly.covers(Point(118.001,32.001)))
            self.assertAlmostEqual(result['network_distance_m'], access + 30*speed_ms('walk'))
            self.assertAlmostEqual(result['network_direct_min']*60, direct)
            self.assertEqual([p['geometry'] for p in result['route_parts']], ['anchor_access','road','anchor_access'])
            self.assertFalse(poly.covers(Point(118.0022,32.002)))
            self.assertFalse(poly.covers(Point(118.0024,32.002)))

    def test_remove_spurs_and_small_detached_blocks_from_result_geometry(self):
        # Two substantial squares and a little square share a road network via
        # spurs. The tiny block is protected only when it becomes an anchor.
        xy = np.vstack((self.xy, [[118.00405,32.002], [118.00405,32.00205], [118.004,32.00205],
                                  [118.006,32.002], [118.007,32.002], [118.007,32.003], [118.006,32.003]]))
        for n,(lon,lat) in enumerate(xy):
            self.walk.add_node(n,x=lon,y=lat)
        index = dict(node_ids=list(self.walk),node_coords=xy,
                     node_tree_hav=BallTree(np.radians(xy[:,::-1]),metric='haversine'))
        self.calc._ensure_graph_spatial_index = lambda _: index
        for u,v in [(0,1),(1,2),(2,3),(3,0),(2,4),(4,5),(5,6),(6,7),(7,4),
                    (4,8),(8,9),(9,10),(10,11),(11,8)]:
            self.street(u,v,2)
            self.street(v,u,2)
        small_centre = Point(118.004025,32.002025)
        for dest in (2,6):
            result = anchored_ppa(self.calc, Point(xy[0]), Point(xy[dest]), 'walk', 5)
            bounds = personal._build_ppa_bounds([], Point(xy[0]), result, 0, speed_ms('walk'))
            area = shape(bounds['geometry'])
            self.assertTrue(area.equals(result['polygon']))
            self.assertTrue(area.covers(Point(118.001,32.001)))
            self.assertTrue(area.covers(Point(118.0065,32.0025)))
            self.assertFalse(area.covers(Point(118.005,32.002)))
            self.assertEqual(area.covers(small_centre), dest == 6)
            self.assertLess(result['prism'].poi_travel_seconds([xy[4]])[0],300)

    def test_block_envelope_does_not_admit_an_infeasible_poi(self):
        for u,v in [(0,1),(1,2),(0,3),(3,2)]:
            self.street(u,v,10)
        result = anchored_ppa(self.calc, Point(self.xy[0]), Point(self.xy[2]), 'walk', 20/60)
        centre = [118.001,32.001]
        self.assertTrue(result['polygon'].covers(Point(centre)))
        self.assertGreater(result['prism'].poi_travel_seconds([centre])[0],20)

    def test_transit_preserves_both_stop_areas_and_the_actual_ride_geometry(self):
        self.street(0,1,10)
        self.street(2,3,10)
        curve = (118.001,32.003)
        transit = nx.DiGraph()
        transit.add_edge('A','B',weight=speed_ms('metro')*4,
                         line_coords=[self.xy[2].tolist(),curve,self.xy[1].tolist()])
        self.calc.transit_networks['metro'] = SimpleNamespace(
            graph=transit, stop_lonlat={'A':self.xy[1],'B':self.xy[2]})
        result = anchored_ppa(self.calc,Point(self.xy[0]),Point(self.xy[3]),'metro',24/60)
        bounds = personal._build_ppa_bounds([],Point(self.xy[0]),result,0,speed_ms('walk'))
        polygon = shape(bounds['geometry'])
        self.assertEqual(polygon.geom_type,'MultiPolygon')
        self.assertEqual(len(polygon.geoms),2)
        self.assertTrue(all(polygon.covers(LineString(self.xy[[u,v]])) for u,v in [(0,1),(2,3)]))
        self.assertFalse(polygon.covers(Point(curve)))
        ride = next(p for p in bounds['route_parts'] if p['geometry']=='transit_ride')
        self.assertEqual(ride['coords'], [self.xy[1,::-1].tolist(), list(curve[::-1]), self.xy[2,::-1].tolist()])

    def test_over_budget_retains_local_commute_without_an_activity_area(self):
        self.street(0,3,90)
        gap = dict(from_activity={'name':'A'},to_activity={'name':'B'},gap_minutes=1,
                   origin_lng=self.xy[0,0],origin_lat=self.xy[0,1],dest_lng=self.xy[3,0],dest_lat=self.xy[3,1])
        with patch.object(daily, '_plan_gap_commute_route') as navigation:
            result = daily._compute_single_gap_ppa(self.calc,gap,'walk',['park'],poi_activity_times={'park':.1})
        navigation.assert_not_called()
        self.assertFalse(result['valid'])
        self.assertTrue(result['has_commute_route'])
        self.assertEqual(result['route_source'],'ppa_supernetwork')
        self.assertEqual(result['commute_time_min'],1.5)
        self.assertEqual(result['elastic_time_min'],0)

    def test_unreachable_gap_in_route_only_schedule_has_unknown_travel_time(self):
        self.street(0,3,90)
        acts = [dict(name=str(n), lng=self.xy[n,0], lat=self.xy[n,1],
                     start_time=start, end_time=end)
                for n,start,end in [(0,460,480),(3,481,490),(0,491,500)]]
        with patch.object(daily,'_get_calculator',return_value=self.calc), \
             patch.object(daily,'_plan_gap_commute_route',return_value=None):
            result = daily.compute_daily_activity_range(acts,['park'],commute_modes=['walk','walk'],
                                                        poi_activity_times={'park':.1})
        self.assertTrue(result['route_only'])
        self.assertEqual(result['activity_space_count'],0)
        self.assertIsNone(result['gap_details'][1]['commute_time_min'])
        self.assertIsNone(result['gap_details'][1]['elastic_time_min'])

    def test_bike_only_link_does_not_connect_disjoint_walking_catchments(self):
        self.street(0,1,10)
        self.street(2,3,10)
        bike = nx.DiGraph()
        bike.add_nodes_from(self.walk.nodes(data=True))
        bike.add_edge(1,2,length=4*speed_ms('bike'))
        self.calc.networks['cycling'] = bike
        self.calc.mode_config['bike'] = {'network':'cycling'}
        result = anchored_ppa(self.calc,Point(self.xy[0]),Point(self.xy[3]),'bike',24/60)
        self.assertEqual(result['polygon'].geom_type, 'MultiPolygon')
        self.assertFalse(result['polygon'].covers(Point(118.001,32.002)))
        self.assertIn('bike',[part['type'] for part in result['route_parts']])

    def test_car_commute_is_preserved_when_no_parking_is_available(self):
        drive = nx.DiGraph()
        drive.add_nodes_from(self.walk.nodes(data=True))
        drive.add_edge(0,3,length=30*speed_ms('car'))
        self.calc.networks['drive'] = drive
        self.calc.mode_config['car'] = {'network':'drive'}
        result = anchored_ppa(self.calc,Point(self.xy[0]),Point(self.xy[3]),'car',1)
        self.assertIsNone(result['polygon'])
        self.assertEqual(result['network_direct_min'],0.5)
        self.assertEqual([part['type'] for part in result['route_parts']],['car'])

    def test_vertex_graph_without_length_attributes_keeps_road_connected(self):
        self.walk.add_edge(0,1)
        result = anchored_ppa(self.calc,Point(self.xy[0]),Point(self.xy[1]),'walk',5)
        self.assertTrue(result['polygon'].covers(LineString(self.xy[[0,1]])))
        self.assertAlmostEqual(result['network_distance_m'],haversine_m(*self.xy[0],*self.xy[1]))


if __name__ == '__main__':
    unittest.main()
