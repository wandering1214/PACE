"""Route-distance sampling and union of directed local activity regions."""
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from scipy.sparse.csgraph import dijkstra

from ppa_geometry import EPS_S, LocalStreetRegions


SAMPLE_INTERVAL_M = 200.
MAX_SAMPLES = 300


@dataclass
class RouteArc:
    start: int
    end: int
    metres: float
    seconds: float
    kind: str


@dataclass
class RouteSample:
    metres: float
    seconds: float
    # Legal street entry points and absolute time from the original origin, in seconds.
    entries: dict


def _arc_cost(graph, start, end):
    lo, hi = graph.indptr[start:start+2]
    pos = lo + np.searchsorted(graph.indices[lo:hi], end)
    return graph.data[pos] if pos < hi and graph.indices[pos] == end else np.inf


def sample_route(network, arcs, driving=False):
    """Sample actual routed distance, including anchors and legal mode-change points."""
    distances = np.r_[0., np.cumsum([arc.metres for arc in arcs])]
    times = np.r_[0., np.cumsum([arc.seconds for arc in arcs])]
    length = distances[-1]
    spacing = max(SAMPLE_INTERVAL_M, length / (MAX_SAMPLES - 1))
    marks = {0., float(length), *np.arange(spacing, length, spacing)}
    # A whole ride or walking transfer can be shorter than one interval.
    for i, arc in enumerate(arcs):
        if arc.kind in ("transit_ride", "transit_access"):
            marks.update((distances[i], distances[i+1]))
    marks = np.asarray(sorted(marks))
    if len(marks) > MAX_SAMPLES:
        marks = marks[np.rint(np.linspace(0, len(marks)-1, MAX_SAMPLES)).astype(int)]

    n = len(network.index['node_coords'])
    def at_node(node, elapsed):
        if node < n:
            return {node: elapsed}
        # Alight/dismount using the actual connector of this stop or shared junction.
        lo, hi = network.graph.indptr[node:node+2]
        return {j: elapsed + w for j,w in zip(network.graph.indices[lo:hi], network.graph.data[lo:hi])
                if j < n}

    # If a station has no walking entrance, continue on the reference trip until
    # a real exit. Sample marks inside a vehicle never create a street connection.
    onward = {}
    exits = [None] * len(arcs)
    for i in reversed(range(len(arcs))):
        arc = arcs[i]
        if arc.end >= 0:
            onward = at_node(arc.end, times[i+1]) or onward
        exits[i] = onward
    samples = []
    for mark in marks:
        i = min(int(np.searchsorted(distances[1:], mark, side='right')), len(arcs)-1)
        arc = arcs[i]
        f = float(np.clip((mark-distances[i]) / arc.metres, 0., 1.)) if arc.metres else 0.
        elapsed = times[i] + f*arc.seconds
        if mark == 0:
            elapsed, entries = 0., at_node(arcs[0].end, times[1])
        elif mark == length:
            elapsed = times[-1]
            entries = at_node(arcs[-1].start, elapsed + arcs[-1].seconds)
        elif arc.start < 0:
            entries = at_node(arc.end, times[i+1])
        elif arc.end < 0:
            entries = at_node(arc.start, elapsed + f*arc.seconds)
        elif f <= 1e-12:
            entries = at_node(arc.start, elapsed) or exits[i]
        else:
            entries = dict(exits[i])
            if arc.start < n and arc.end < n and not driving:
                rev = _arc_cost(network.graph, arc.end, arc.start)
                if np.isfinite(rev):
                    entries[arc.start] = min(entries.get(arc.start, np.inf), elapsed + f*rev)
        samples.append(RouteSample(float(mark), float(elapsed), entries))
    return samples


def local_region_union(graph, samples, lower_bound, onward, budget, parking_sites=None):
    """Compute directed arrival labels and retain local street sets for separate polygonization.

    A common onward label means min_k(arrival_k + onward) = min_k(arrival_k) + onward,
    including for a through-edge. No single global origin search substitutes for the samples.
    """
    allowed = np.flatnonzero(lower_bound + onward <= budget + EPS_S)
    merged = np.full(graph.shape[0], np.inf)
    counts = []
    if not len(allowed):
        return merged, [0]*len(samples), None
    compact = graph[allowed][:,allowed].tocsr()
    regions = LocalStreetRegions(compact, allowed) if parking_sites is None else None
    ids = np.full(graph.shape[0], -1, dtype=int)
    ids[allowed] = np.arange(len(allowed))
    if parking_sites is not None:
        lots, after_parking = parking_sites
        in_bounds = ids[lots] >= 0
        lot_nodes, finish = ids[lots[in_bounds]], after_parking[in_bounds]
    earliest = {}
    for sample in samples:
        for node, time in sample.entries.items():
            earliest[node] = min(earliest.get(node, np.inf), time)

    @lru_cache(maxsize=8)
    def distances(node):
        return dijkstra(compact, indices=ids[node], limit=max(0., budget-earliest[node]) + EPS_S)

    best = np.full(len(allowed), np.inf)
    remaining = onward[allowed]
    for sample in samples:
        local = np.full(len(allowed), np.inf)
        for node, prefix in sample.entries.items():
            if ids[node] >= 0 and prefix <= budget + EPS_S:
                np.minimum(local, distances(node) + prefix, out=local)
        fits = local + remaining <= budget + EPS_S
        if regions is not None:
            regions.add(local, remaining, budget)
            counts.append(int(np.count_nonzero(fits)))
        else:
            counts.append(int(np.count_nonzero(local[lot_nodes] + finish <= budget + EPS_S)))
        np.minimum(best, local, out=best, where=fits)
    merged[allowed] = best
    return merged, counts, regions
