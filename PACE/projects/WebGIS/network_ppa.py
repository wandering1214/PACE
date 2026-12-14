"""Single flexible activity between fixed anchors, in a static multi-state supernetwork.

Qin & Liao (2025), doi:10.1016/j.jtrangeo.2025.104439, section 2.
A transaction is evaluated at one physical location with compatible mode and
vehicle states on both sides. State copies are evaluated implicitly.
"""
from dataclasses import dataclass
from functools import cached_property
from threading import RLock
from typing import Union

import numpy as np
from scipy.sparse import bmat, csr_matrix
from scipy.sparse.csgraph import dijkstra
from ppa_geometry import StreetEdges, stop_envelope
from ppa_sampling import RouteArc, SAMPLE_INTERVAL_M, local_region_union, sample_route
from transport_modes import haversine_m, normalize_route_mode_for_calc, speed_ms
from walk_anchors import WalkStreetIndex, split_streets

_EARTH_M = 6371000.0
_CACHE_LOCK = RLock()
_EPS_S = 1e-7
# Local modelling assumptions, in metres. Connections are charged at walking speed.
FACILITY_ACCESS_M = 250.0


def _snap(index, lonlat):
    radians = np.radians(np.asarray(lonlat)[:, ::-1])
    distance, node = index["node_tree_hav"].query(radians, k=1)
    return node[:, 0], distance[:, 0] * _EARTH_M


def _directions(data, mode, directed):
    """Interpret the local Geofabrik road attributes. Untagged directed arcs stay directed."""
    if mode is None:
        return True, not directed
    specific = {"walk": "oneway:foot", "bike": "oneway:bicycle"}.get(mode)
    override = data.get(specific) if specific else None
    generic = str(data.get("oneway", "")).strip()
    if override is not None:
        value = str(override).lower()
        if value in ("yes", "true", "1"):
            return True, False
        if value == "-1":
            return False, True
        if value in ("no", "false", "0"):
            return True, True
    if generic in ("F", "T", "B"):
        if mode == "walk" or generic == "B":
            return True, True
        return generic == "F", generic == "T"
    return True, not directed


def _travel_matrix(graph, ids, length_key, speed, road_mode=None):
    """Min-time parallel arcs after restoring the permitted travel directions."""
    lookup = {node: i for i, node in enumerate(ids)}
    rows, cols, seconds = [], [], []
    directed = graph.is_directed()
    for u, v, data in graph.edges(data=True):
        length = data.get(length_key)
        if length is None and road_mode is not None:
            # Some city GraphMLs store the road vertices but omit segment lengths.
            a, b = graph.nodes[u], graph.nodes[v]
            length = haversine_m(float(a['x']), float(a['y']), float(b['x']), float(b['y']))
        length = float(length) if length is not None else np.nan
        if not np.isfinite(length) or length < 0:
            continue
        i, j = lookup[u], lookup[v]
        forward, backward = _directions(data, road_mode, directed)
        if forward:
            rows.append(i)
            cols.append(j)
            seconds.append(length / speed)
        if backward and (not forward or i != j):
            rows.append(j)
            cols.append(i)
            seconds.append(length / speed)
    shape = (len(ids), len(ids))
    if not seconds:
        return csr_matrix(shape, dtype=float)
    rows, cols, seconds = map(np.asarray, (rows, cols, seconds))
    order = np.lexsort((cols, rows))
    rows, cols, seconds = rows[order], cols[order], seconds[order]
    first = np.r_[0, np.flatnonzero((rows[1:] != rows[:-1]) | (cols[1:] != cols[:-1])) + 1]
    return csr_matrix((np.minimum.reduceat(seconds, first), (rows[first], cols[first])), shape=shape)


@dataclass
class TravelNetwork:
    index: dict
    graph: csr_matrix
    reverse: csr_matrix
    xy: np.ndarray
    # (first state index, travel mode, original node IDs, road or transit network)
    layers: tuple = ()

    @cached_property
    def street_edges(self):
        return StreetEdges(self.graph, len(self.index["node_coords"]))

    @cached_property
    def walk_street_index(self):
        return WalkStreetIndex(self.xy, self.street_edges)

    @cached_property
    def symmetric(self):
        a, b = self.graph, self.reverse
        return (np.array_equal(a.indptr, b.indptr) and np.array_equal(a.indices, b.indices)
                and np.array_equal(a.data, b.data))


def _road_network(calc, mode):
    key = calc.mode_config.get(mode, {}).get("network")
    road = calc.networks.get(key)
    if road is None or not len(road):
        return None
    index = calc._ensure_graph_spatial_index(key)
    cache = index.setdefault("ppa_supernetworks", {})
    if mode not in cache:
        matrix = _travel_matrix(road, index["node_ids"], "length", speed_ms(mode), mode)
        cache[mode] = TravelNetwork(index, matrix, matrix.T.tocsr(), index["node_coords"],
                                    ((0, mode, index["node_ids"], road),))
    return cache[mode]


def _mode_network(calc, mode, transfers=False):
    if calc is None:
        return None
    with _CACHE_LOCK:
        if mode in ("walk", "car"):
            return _road_network(calc, mode)
        walk = _road_network(calc, "walk")
        if walk is None:
            return None
        layers = ("bus", "metro") if transfers and mode in ("bus", "metro", "public") else (mode,)
        cache = walk.index["ppa_supernetworks"]
        if layers in cache:
            return cache[layers]
        blocks, links, coords = [walk.graph], [], [walk.xy]
        route_layers = list(walk.layers)
        for layer in layers:
            if layer == "bike":
                bike = _road_network(calc, "bike")
                if bike is None:
                    continue
                matrix, xy, max_link = bike.graph, bike.xy, 1.0  # dismount at shared junctions
                ids, source_graph = bike.index["node_ids"], calc.networks[calc.mode_config["bike"]["network"]]
            else:
                transit = calc.transit_networks.get(layer)
                if transit is None or not len(transit.graph):
                    continue
                stops = list(transit.graph)
                matrix = _travel_matrix(transit.graph, stops, "weight", speed_ms(layer))
                xy = np.array([transit.stop_lonlat[s] for s in stops])
                max_link = FACILITY_ACCESS_M
                ids, source_graph = stops, transit
            nodes, offsets = _snap(walk.index, xy)
            valid = offsets <= max_link
            link = csr_matrix((offsets[valid] / speed_ms("walk"), (nodes[valid], np.flatnonzero(valid))),
                              shape=(len(walk.xy), len(xy)))
            route_layers.append((sum(len(c) for c in coords), layer, ids, source_graph))
            blocks.append(matrix)
            coords.append(xy)
            links.append(link)
        if not links:
            return None
        grid = [[None] * len(blocks) for _ in blocks]
        for i, block in enumerate(blocks):
            grid[i][i] = block
        for i, link in enumerate(links, 1):
            grid[0][i], grid[i][0] = link, link.T
        matrix = bmat(grid, format="csr")
        cache[layers] = TravelNetwork(walk.index, matrix, matrix.T.tocsr(), np.vstack(coords), tuple(route_layers))
        return cache[layers]


def _parking_links(calc, drive, pedestrian):
    """Public car parks and roadside parking only. Each row identifies the same facility in both layers."""
    with _CACHE_LOCK:
        cache = drive.index
        if "ppa_parking_links" not in cache:
            entry = calc.poi_trees.get("transportation_station")
            if entry is None:
                return None
            _, xy, table = entry
            if "类别" not in table:
                return None
            mask = table["类别"].fillna("").str.contains(r"停车场;(?:公共停车场|路边停车场)(?:[|;]|$)", regex=True)
            # Non-motor parking is sometimes assigned the same POI category.
            if "名称" in table:
                mask &= ~table["名称"].fillna("").str.contains("非机动车|自行车停", regex=True)
            xy = np.asarray(xy)[mask.to_numpy()]
            if not len(xy):
                return None
            d, dm = _snap(drive.index, xy)
            w, wm = _snap(pedestrian.index, xy)
            ok = (dm <= FACILITY_ACCESS_M) & (wm <= FACILITY_ACCESS_M)
            cache["ppa_parking_links"] = xy[ok], d[ok], w[ok], (dm[ok] + wm[ok]) / speed_ms("walk")
        return cache["ppa_parking_links"]


def _window_margin(before, after, start, end, stay, opening, closing):
    """Maximum extra time on each leg, in seconds, for a single parking state."""
    return np.minimum.reduce((
        ((end - start - stay) * 60 - before - after) / 2,
        (closing - start - stay) * 60 - before,
        (end - opening - stay) * 60 - after,
    ))


@dataclass
class ParkedWalk:
    """Exact implicit parking states on a symmetric walking layer, including time windows."""
    graph: csr_matrix
    hubs: np.ndarray
    before: np.ndarray  # origin to this parking site's walking node
    after: np.ndarray   # same walking node back to the vehicle and on to destination

    def _seeded_distances(self, seeds, limit):
        # Multiple physical car parks can connect to one walking node. Minimize
        # the complete state-specific seed BEFORE merging their walking labels.
        n = self.graph.shape[0]
        costs = np.full(n, np.inf)
        np.minimum.at(costs, self.hubs, seeds)
        nodes = np.flatnonzero(costs <= limit + _EPS_S)
        initial = csr_matrix((costs[nodes], (np.zeros(len(nodes), dtype=int), nodes)), shape=(1, n))
        augmented = bmat([[self.graph, None], [initial, csr_matrix((1, 1))]], format="csr")
        return dijkstra(augmented, indices=n, limit=limit + _EPS_S)[:n]

    def via_seconds(self, budget):
        # min_p [before_p + after_p + 2 * walk(p,x)].
        return 2 * self._seeded_distances((self.before + self.after) / 2, budget / 2)

    def fits_window(self, nodes, offsets, start, end, stay, windows):
        result = np.zeros(len(nodes), dtype=bool)
        for opening, closing in windows:
            if closing - opening + _EPS_S / 60 < stay:
                continue
            # At a given p all three bounds constrain the SAME walking leg.
            radius = _window_margin(self.before, self.after, start, end, stay, opening, closing)
            maximum = float(radius.max())
            if maximum >= -_EPS_S:
                maximum = max(0., maximum)
                costs = self._seeded_distances(maximum - radius, maximum)
                result |= costs[nodes] + offsets <= maximum + _EPS_S
        return result


@dataclass
class DirectedParkedTrips:
    """Keep the parking identity on asymmetric walking or public transport layers."""
    network: TravelNetwork
    hubs: np.ndarray
    before: np.ndarray
    after: np.ndarray

    def via_seconds(self, budget, crossed=None):
        n = len(self.network.index["node_coords"])
        via = np.full(n, np.inf)
        # Parking sites at the same access node share both onward search trees.
        base = np.full(n, np.inf)
        np.minimum.at(base, self.hubs, self.before + self.after)
        for hub in np.flatnonzero(np.isfinite(base)):
            limit = max(0., budget - base[hub]) + _EPS_S
            outward = dijkstra(self.network.graph, indices=hub, limit=limit)[:n]
            inward = dijkstra(self.network.reverse, indices=hub, limit=limit)[:n]
            np.minimum(via, base[hub] + outward + inward, out=via)
            if crossed is not None:
                # Both labels must belong to the same parked car.
                crossed |= self.network.street_edges.crossings(outward, inward, budget - base[hub])
        return via

    def fits_window(self, nodes, offsets, start, end, stay, windows):
        result = np.zeros(len(nodes), dtype=bool)
        limit = (end - start - stay) * 60 + _EPS_S
        if limit < 0:
            return result
        for node in np.unique(nodes):
            # Query from the POI towards all possible parking states. A POI's
            # off-network offset applies to both legs, so the smallest valid
            # margin for a given state can be compared to all colocated POIs.
            to_poi = dijkstra(self.network.reverse, indices=node, limit=limit)[self.hubs] + self.before
            from_poi = dijkstra(self.network.graph, indices=node, limit=limit)[self.hubs] + self.after
            indices = np.flatnonzero(nodes == node)
            for opening, closing in windows:
                if closing - opening + _EPS_S / 60 < stay:
                    continue
                margin = _window_margin(to_poi, from_poi, start, end, stay, opening, closing)
                result[indices] |= offsets[indices] <= margin.max() + _EPS_S
        return result


def _parking_states(calc, drive, pedestrian, forward, backward, budget, destination, samples):
    sites = _parking_links(calc, drive, pedestrian)
    if sites is None:
        return None, [], 0, [0]*len(samples)
    _, d, w, access = sites
    (dest,), (snap,) = _snap(pedestrian.index, [destination])
    to_dest = dijkstra(pedestrian.reverse, indices=dest, limit=budget + _EPS_S) + snap/speed_ms("walk")
    after = backward[d] + access
    # The continuation from a given lot is independent of the route sample.
    # Merge sample-to-lot labels before its potentially expensive walking searches.
    arrival, counts, _ = local_region_union(
        drive.graph, samples, forward, np.zeros_like(forward), budget,
        parking_sites=(d, access + np.minimum(after, to_dest[w])))
    before = arrival[d] + access
    cost = before + after
    pickup = cost <= budget + _EPS_S
    parked = None
    if np.any(pickup):
        labels = w[pickup], before[pickup], after[pickup]
        parked = (ParkedWalk(pedestrian.graph, *labels) if pedestrian.symmetric
                  else DirectedParkedTrips(pedestrian, *labels))
    # A traveler may also leave the vehicle at that lot and finish without it.
    finish = before + to_dest[w] <= budget + _EPS_S
    states = []
    if np.any(finish):
        n = len(pedestrian.index["node_coords"])
        seeds = np.full(pedestrian.graph.shape[0], np.inf)
        np.minimum.at(seeds, w[finish], before[finish])
        hubs = np.flatnonzero(np.isfinite(seeds))
        links = csr_matrix((seeds[hubs], (np.zeros(len(hubs), dtype=int), hubs)), shape=(1,len(seeds)))
        augmented = bmat([[pedestrian.graph, None], [links, csr_matrix((1,1))]], format='csr')
        first = dijkstra(augmented, indices=len(seeds), limit=budget + _EPS_S)
        states = [(first[:n], to_dest[:n])]
    return parked, states, int(np.count_nonzero(pickup | finish)), counts


@dataclass
class NetworkPrism:
    road_index: dict
    states: list
    via_seconds: np.ndarray
    budget_seconds: float
    parking: Union[ParkedWalk, DirectedParkedTrips, None] = None
    walking: Union[TravelNetwork, None] = None

    def poi_travel_seconds(self, lonlat):
        nodes, offset = _snap(self.road_index, lonlat)
        if self.walking is not None:
            arrival, departure = self._walking_legs(lonlat, nodes, offset)
            return arrival + departure
        return self.via_seconds[nodes] + 2 * offset / speed_ms("walk")

    def _walking_legs(self, lonlat, nodes, offsets):
        return self.walking.walk_street_index.leg_times(
            np.asarray(lonlat), nodes, offsets, *self.states[0], self.road_index.get("walk_cuts", {}))

    def fits_window(self, lonlat, start, end, stay, windows):
        """Minute-of-day interval(s); waiting is allowed. Never combine different parking states."""
        nodes, offset = _snap(self.road_index, lonlat)
        result = np.zeros(len(nodes), dtype=bool)
        if self.parking is not None:
            result |= self.parking.fits_window(nodes, offset / speed_ms("walk"), start, end, stay, windows)
        if self.walking is not None:
            legs = [self._walking_legs(lonlat, nodes, offset)]
        else:
            access = offset / speed_ms("walk")
            legs = [(a[nodes] + access, b[nodes] + access) for a, b in self.states]
        for arrival, departure in legs:
            earliest = start * 60 + arrival
            latest = end * 60 - departure
            for opening, closing in windows:
                result |= (np.maximum(earliest, opening * 60) + stay * 60
                           <= np.minimum(latest, closing * 60) + _EPS_S)
        return result


def _reference_route(network, path, anchors, snaps, trace=None):
    """Reconstruct geometry, modes and distances from the arcs used for the direct time."""
    parts = []
    distance_m = 0.0
    def append(mode, geometry, xy, length):
        nonlocal distance_m
        distance_m += length
        if not parts or (parts[-1]["type"], parts[-1]["geometry"]) != (mode, geometry):
            parts.append({"type": mode, "geometry": geometry, "coords": []})
        coords = parts[-1]["coords"]
        for lon, lat in xy:
            point = [float(lat), float(lon)]
            if not coords or coords[-1] != point:
                coords.append(point)

    access_type = "anchor_access"
    append("walk", access_type, [anchors[0], network.xy[path[0]]], snaps[0])
    if trace is not None:
        trace.append(RouteArc(-1, path[0], snaps[0], snaps[0]/speed_ms("walk"), access_type))
    starts = [layer[0] for layer in network.layers]
    layers = np.searchsorted(starts, path, side="right") - 1
    for i, (u, v) in enumerate(zip(path, path[1:])):
        start, mode, ids, source = network.layers[layers[i]]
        a, b = network.xy[u], network.xy[v]
        coords = [a, b]
        transfer_distance = None
        if layers[i] != layers[i + 1]:
            mode, geometry = "walk", "transit_access"
        elif mode in ("metro", "bus"):
            s, t = ids[u-start], ids[v-start]
            data = source.graph.get_edge_data(s, t, default={})
            line = (data.get("line_coords") or getattr(source, "edge_line_coords", {}).get((s, t)))
            geometry = "transit_ride"
            if line is not None and len(line) >= 2:
                if np.linalg.norm(np.asarray(line[-1]) - a) < np.linalg.norm(np.asarray(line[0]) - a):
                    line = line[::-1]
                coords = [a, *line, b]
            else:
                from Get_Network import COLLOCATE_ROUND, TRANSFER_PENALTY_M
                if (data.get("weight") == TRANSFER_PENALTY_M and
                        np.array_equal(np.round(a, COLLOCATE_ROUND), np.round(b, COLLOCATE_ROUND))):
                    mode, geometry = "walk", "transit_access"
                    transfer_distance = haversine_m(*a, *b)
        else:
            geometry = "road"
        length = (float(network.graph[u, v]) * speed_ms(mode)
                  if transfer_distance is None else transfer_distance)
        # Co-located transit transfers may carry a time penalty, but have no physical length.
        if mode in ("metro", "bus") and np.array_equal(a, b) and len(coords) == 2:
            length = 0.
        append(mode, geometry, coords, length)
        if trace is not None:
            trace.append(RouteArc(u, v, length, float(network.graph[u,v]), geometry))
    append("walk", access_type, [network.xy[path[-1]], anchors[1]], snaps[1])
    if trace is not None:
        trace.append(RouteArc(path[-1], -1, snaps[1], snaps[1]/speed_ms("walk"), access_type))
    route = []
    for part in parts:
        for point in part["coords"]:
            if not route or point != route[-1]:
                route.append(point)
    return {"route_coords": route, "route_parts": [p for p in parts if len(p["coords"]) >= 2],
            "network_distance_m": float(distance_m), "route_source": "ppa_supernetwork"}


def _route_from_tree(network, o, d, prev, anchors, snaps, direct_seconds, trace=None):
    path = [d]
    while path[-1] != o:
        path.append(prev[path[-1]])
    result = _reference_route(network, path[::-1], anchors, snaps, trace)
    result["network_direct_min"] = float(direct_seconds / 60)
    return result


def _attach_trip_sites(network, coords, mode):
    nodes, offsets = _snap(network.index, coords)
    if mode != "walk" or np.all(offsets <= 1e-5):
        return network, nodes, offsets
    cuts, extra = network.walk_street_index.locate(np.asarray(coords), nodes, offsets)
    if not extra:
        return network, nodes, offsets
    xy = np.vstack((network.xy, extra))
    graph = split_streets(network.graph, network.street_edges, cuts, len(xy))
    index = {**network.index, "node_coords": xy, "walk_cuts": cuts}
    return TravelNetwork(index, graph, graph.T.tocsr(), xy, network.layers), nodes, offsets


def unrestricted_reference(calc, origin, destination, commute_mode, allow_transfers=False):
    """Get a reference commute on the same network even if no activity fits."""
    mode = normalize_route_mode_for_calc(commute_mode)
    network = _mode_network(calc, mode, allow_transfers)
    if network is None:
        return {}
    anchors = [origin, destination]
    network, (o, d), snaps = _attach_trip_sites(network, anchors, mode)
    forward, prev = dijkstra(network.graph, indices=o, return_predecessors=True)
    if not np.isfinite(forward[d]):
        return {}
    direct = forward[d] + snaps.sum() / speed_ms("walk")
    return _route_from_tree(network, o, d, prev, anchors, snaps, direct)


def anchored_ppa(calc, origin, destination, commute_mode, travel_minutes, allow_transfers=False):
    """Forward and reverse travel labels matched at the same activity/vehicle state."""
    mode = normalize_route_mode_for_calc(commute_mode)
    budget = float(travel_minutes) * 60
    empty = {"polygon": None, "method": "route_sample_union_ppa", "reachable_node_count": 0}
    if not np.isfinite(budget) or budget < 0:
        return {**empty, "reason": "活动停留时间超过可用总时长"}
    network = _mode_network(calc, mode, allow_transfers)
    if network is None:
        return {**empty, "reason": "缺少该交通方式的路网，无法计算网络活动空间"}
    anchors = [(origin.x, origin.y), (destination.x, destination.y)]
    original_walk = network if mode == "walk" else None
    network, (o, d), snaps = _attach_trip_sites(network, anchors, mode)
    enter, leave = snaps / speed_ms("walk")
    limit = budget - enter - leave + _EPS_S
    if limit < 0 and mode != "car":
        return {**empty, "reason": "起终点步行接入路网所需时间超过出行预算"}
    search_limit = np.inf if mode == "car" else limit
    forward, prev = dijkstra(network.graph, indices=o, limit=search_limit, return_predecessors=True)
    if not np.isfinite(forward[d]):
        return {**empty, "reason": "在可用时间内无法沿所选路网从起点到达终点"}
    backward = dijkstra(network.reverse, indices=d, limit=max(0., limit))
    forward += enter
    backward += leave
    trace = []
    reference = _route_from_tree(network, o, d, prev, anchors, snaps, forward[d] + leave, trace)
    samples = sample_route(network, trace, driving=(mode == "car"))
    parking_count = 0
    parked = None
    activity_network = network
    if mode == "car":
        walk = _mode_network(calc, "walk")
        if walk is None:
            return {**empty, **reference, "reason": "缺少停车后接驳的步行路网"}
        activity_network = (_mode_network(calc, "public", True) if allow_transfers else None) or walk
        regions = None
        parked, states, parking_count, counts = _parking_states(
            calc, network, activity_network, forward, backward, budget, anchors[1], samples)
        if not parking_count:
            return {**empty, **reference,
                    "reason": "预算内没有可停车并完成后续行程的公共停车设施"}
    else:
        n = len(network.index["node_coords"])
        # Leave the reference route on foot. After the visit all enabled onward
        # modes and transfers are available again, subject to the reverse tree.
        walk_graph = network.graph if len(forward) == n else network.graph[:n,:n]
        arrival, counts, regions = local_region_union(walk_graph, samples, forward[:n], backward[:n], budget)
        states = [(arrival, backward[:n])]
    n = len(activity_network.index["node_coords"])
    edges = activity_network.street_edges if regions is None else None
    crossed = np.zeros(len(edges.u), dtype=bool) if edges is not None else None
    if isinstance(parked, DirectedParkedTrips):
        via = parked.via_seconds(budget, crossed)
    elif parked is not None:
        via = parked.via_seconds(budget)[:n]
    else:
        via = np.full(n, np.inf)
    for before, after in states:
        np.minimum(via, before + after, out=via)
        if regions is None:
            crossed |= edges.crossings(before, after, budget)
    feasible = via <= budget + _EPS_S
    shape = stop_envelope(activity_network, via, budget, crossed,
                          reference["route_parts"] if mode != "car" else [],
                          anchors if mode != "car" else [], regions)
    return {
        **reference, "polygon": shape, "method": "route_sample_union_ppa",
        "reachable_node_count": int(feasible[:len(original_walk.xy)].sum() if original_walk else feasible.sum()),
        "sample_count": len(samples), "sample_interval_m": SAMPLE_INTERVAL_M,
        "route_samples": [{"distance_m": round(s.metres, 2), "elapsed_s": round(s.seconds, 3),
                           ("feasible_parking_sites" if mode == "car" else "feasible_walking_nodes"): count}
                          for s,count in zip(samples, counts)],
        "travel_budget_min": float(travel_minutes),
        "eligible_parking_count": parking_count,
        "parking_states_evaluated": parking_count,
        "prism": NetworkPrism(activity_network.index, states, via, budget, parked, original_walk),
    }
