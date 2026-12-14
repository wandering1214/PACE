"""Attach trip locations to a walking street, respecting its directed travel costs."""
import numpy as np
from scipy.sparse import csr_matrix
from shapely import STRtree, linestrings, points

from transport_modes import EARTH_RADIUS_M, speed_ms


class WalkStreetIndex:
    """Spatial index over the straight street segments in the local GraphML."""

    def __init__(self, xy, edges):
        self.xy = xy
        self.edges = edges
        # Scale longitude for the city's latitude before measuring point-to-street distances.
        self.scale = np.array([np.cos(np.radians(np.mean(xy[:, 1]))), 1.])
        segments = np.stack((xy[edges.u], xy[edges.v]), axis=1) * self.scale
        self.tree = STRtree(linestrings(segments))

    def project(self, coords, offsets):
        """For each interior projection, return its input row, edge and fraction."""
        sites = np.flatnonzero(offsets > 1e-5)
        if not len(sites) or not len(self.tree):
            return sites[:0], sites[:0], np.array([]), np.empty((0, 2))
        pts = coords[sites]
        # Equal-distance segments may occur at crossings. Use a stable edge ID
        # for the attachment without connecting otherwise separate roads.
        query, edge = self.tree.query_nearest(points(pts * self.scale))
        order = np.lexsort((edge, query))
        first = np.r_[True, np.diff(query[order]) != 0]
        edges = edge[order[first]]
        a, b = self.xy[self.edges.u[edges]], self.xy[self.edges.v[edges]]
        delta = (b - a) * self.scale
        squared = np.sum(delta * delta, axis=1)
        dot = np.sum((pts - a) * self.scale * delta, axis=1)
        frac = np.clip(np.divide(dot, squared, out=np.zeros_like(dot), where=squared > 0), 0, 1)
        projected = a + frac[:, None] * (b - a)
        half_delta = np.radians(pts - projected) * 0.5
        h = (np.sin(half_delta[:, 1])**2 + np.cos(np.radians(pts[:, 1]))
             * np.cos(np.radians(projected[:, 1])) * np.sin(half_delta[:, 0])**2)
        metres = 2 * EARTH_RADIUS_M * np.arcsin(np.sqrt(np.clip(h, 0, 1)))
        # Prefer the original node at endpoints and preserve nearer isolated nodes.
        inside = (frac > 1e-12) & (frac < 1 - 1e-12) & (metres <= offsets[sites] + 1e-5)
        offsets[sites[inside]] = metres[inside]
        return sites[inside], edges[inside], frac[inside], projected[inside]

    def locate(self, coords, nearest_nodes, offsets):
        """Split each touched edge just once, including repeated stops on the same street."""
        cuts, extra = {}, []
        for i, edge, fraction, projected in zip(*self.project(coords, offsets)):
            positions = cuts.setdefault(edge, {})
            key = round(float(fraction), 12)
            if key not in positions:
                positions[key] = len(self.xy) + len(extra)
                extra.append(projected)
            nearest_nodes[i] = positions[key]
        return cuts, extra

    def leg_times(self, coords, nodes, offsets, before, after, cuts):
        """Interpolate both directed labels at a POI, including trip-local split points."""
        sites, edges, frac, _ = self.project(coords, offsets)
        arrival, departure = before[nodes], after[nodes]
        left, right = self.edges.u[edges].copy(), self.edges.v[edges].copy()
        dl, dr = frac.copy(), 1. - frac
        for edge, positions in cuts.items():
            mask = edges == edge
            stops = [(0., self.edges.u[edge]), *sorted(positions.items()), (1., self.edges.v[edge])]
            fractions, vertices = map(np.asarray, zip(*stops))
            i = np.searchsorted(fractions, frac[mask], side='right') - 1
            left[mask], right[mask] = vertices[i], vertices[i+1]
            dl[mask], dr[mask] = frac[mask] - fractions[i], fractions[i+1] - frac[mask]
        uv, vu = self.edges.uv[edges], self.edges.vu[edges]
        def partial(cost, fraction):
            # A point exactly at a split vertex pays zero in either direction.
            return np.multiply(cost, fraction, out=np.zeros_like(fraction), where=fraction > 1e-12)
        arrival[sites] = np.minimum(before[left] + partial(uv, dl), before[right] + partial(vu, dr))
        departure[sites] = np.minimum(after[left] + partial(vu, dl), after[right] + partial(uv, dr))
        access = offsets / speed_ms("walk")
        return arrival + access, departure + access


def split_streets(graph, edges, cuts, size):
    """Replace only the selected arcs, in a query-local copy; never join crossing ways."""
    arcs = graph.tocoo()
    keep = np.ones(graph.nnz, dtype=bool)
    rows, cols, times = [], [], []
    for edge, positions in cuts.items():
        u, v = edges.u[edge], edges.v[edge]
        stops = [(0., u), *sorted(positions.items()), (1., v)]
        for start, end, cost in ((u, v, edges.uv[edge]), (v, u, edges.vu[edge])):
            if not np.isfinite(cost):
                continue
            lo, hi = graph.indptr[start:start + 2]
            arc = lo + np.searchsorted(graph.indices[lo:hi], end)
            keep[arc] = False
            for (f, a), (g, b) in zip(stops, stops[1:]):
                rows.append(a if start == u else b)
                cols.append(b if start == u else a)
                times.append(cost * (g - f))
    return csr_matrix((np.r_[arcs.data[keep], times],
                       (np.r_[arcs.row[keep], rows], np.r_[arcs.col[keep], cols])),
                      shape=(size, size))
