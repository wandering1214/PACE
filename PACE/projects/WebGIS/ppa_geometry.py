"""Cartographic envelopes of feasible stop locations on the street layer."""
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from shapely import get_parts, is_valid, linestrings, make_valid, polygonize, union_all
from shapely.affinity import affine_transform
from shapely.geometry import LineString, Point, Polygon


# A zero-width line or a single node needs a stroke to be visible as a polygon.
# This is in metres and is never used to admit a POI or to increase a time budget.
DISPLAY_STROKE_M = 1.0
# Minimum area of a detached patch, relative to the largest contiguous block area.
MIN_BLOCK_AREA_FRACTION = 0.01
EPS_S = 1e-7


class StreetEdges:
    """One straight street segment per node pair in the local GraphML; times are directed."""
    def __init__(self, graph, n):
        arcs = graph[:n, :n].tocoo()
        u, v = np.minimum(arcs.row, arcs.col), np.maximum(arcs.row, arcs.col)
        ordered = u < v
        u, v = u[ordered], v[ordered]
        keys, inverse = np.unique(u.astype(np.int64) * n + v, return_inverse=True)
        self.u, self.v = keys // n, keys % n
        self.uv = np.full(len(keys), np.inf)
        self.vu = np.full(len(keys), np.inf)
        direction = arcs.row[ordered] == u
        self.uv[inverse[direction]] = arcs.data[ordered][direction]
        self.vu[inverse[~direction]] = arcs.data[ordered][~direction]

    def crossings(self, before, after, budget):
        return ((before[self.u] + self.uv + after[self.v] <= budget + EPS_S)
                | (before[self.v] + self.vu + after[self.u] <= budget + EPS_S))

    def complete_segments(self, via, budget, crossed):
        # Each end can also reach part of a two-way segment and return there.
        # When the two reachable portions meet, the whole segment is feasible.
        u, v = self.u, self.v
        cost = self.uv + self.vu
        slack = np.maximum(budget - via, 0)
        meet = np.isfinite(cost) & (slack[u] + slack[v] >= cost)
        return (crossed | meet) & (via[u] <= budget + EPS_S) & (via[v] <= budget + EPS_S)


def _area_parts(geometry):
    """Keep the area of a repaired face, including polygons nested in collections."""
    if geometry.geom_type == "Polygon":
        if not geometry.is_empty:
            yield geometry
    elif geometry.geom_type in ("GeometryCollection", "MultiPolygon"):
        for part in geometry.geoms:
            yield from _area_parts(part)


def _street_blocks(xy, u, v):
    """Polygonize full feasible roads within each network-connected component."""
    if len(u) < 3:
        return []
    nodes = np.unique(np.concatenate((u, v)))
    row, col = np.searchsorted(nodes, u), np.searchsorted(nodes, v)
    links = coo_matrix((np.ones(len(u), dtype=bool), (row, col)), shape=(len(nodes), len(nodes)))
    _, labels = connected_components(links, directed=False)
    group = labels[row]
    order = np.argsort(group)
    groups = np.split(order, np.flatnonzero(np.diff(group[order])) + 1)
    faces = []
    for indices in groups:
        if len(indices) >= 3:
            segments = np.stack((xy[u[indices]], xy[v[indices]]), axis=1)
            faces.extend(get_parts(polygonize(linestrings(segments))))
    if not faces:
        return []
    # Network connectivity and planar crossings need not coincide. Polygonize can
    # therefore assign a hole that crosses its shell. Repair only those faces,
    # retaining all area pieces and discarding collapsed lines before the overlay.
    valid = is_valid(faces)
    if not np.all(valid):
        faces = np.asarray(faces, dtype=object)
        repaired = make_valid(faces[~valid])
        faces = list(faces[valid])
        for geometry in repaired:
            faces.extend(_area_parts(geometry))
    return get_parts(union_all(faces))


class LocalStreetRegions:
    """Local feasible street sets; subsets have no effect on the polygon union."""

    def __init__(self, graph, nodes):
        self.edges = StreetEdges(graph, len(nodes))
        self.nodes = nodes
        self.masks = []

    def add(self, arrival, onward, budget):
        edges = self.edges
        full = edges.complete_segments(arrival + onward, budget, edges.crossings(arrival, onward, budget))
        if not np.any(full):
            return
        mask = np.packbits(full)
        if any(not np.any(mask & ~other) for other in self.masks):
            return
        self.masks = [other for other in self.masks if np.any(other & ~mask)]
        self.masks.append(mask)

    def blocks(self, xy):
        polygons = []
        edges = self.edges
        local_xy = xy[self.nodes]
        for mask in self.masks:
            full = np.unpackbits(mask, count=len(edges.u)).astype(bool)
            polygons.extend(_street_blocks(local_xy, edges.u[full], edges.v[full]))
        return get_parts(union_all(polygons))


def stop_envelope(network, via, budget, crossed, walk_parts, anchors, regions=None):
    """Keep coherent street blocks and the walking portions of the reference trip."""
    feasible = np.flatnonzero(via <= budget + EPS_S)
    if not len(feasible):
        return None
    xy = network.index['node_coords']
    origin = xy[feasible[0]]
    sy = np.pi * 6371000.0 / 180
    scale = np.array([sy * np.cos(np.radians(origin[1])), sy])

    metric_xy = (xy - origin) * scale
    if regions is None:
        edges = network.street_edges
        full = edges.complete_segments(via, budget, crossed)
        blocks = _street_blocks(metric_xy, edges.u[full], edges.v[full])
    else:
        blocks = regions.blocks(metric_xy)
    # Route parts are [lat, lon]. Only actual walking on the street layer and
    # paid anchor access are protected. Motorized through-routes cannot form a PPA.
    protected = [Point((np.asarray(pt) - origin) * scale) for pt in anchors]
    for part in walk_parts:
        if part['type'] == 'walk' and part['geometry'] in ('road', 'anchor_access'):
            coords = np.asarray(part['coords'])[:, ::-1]
            protected.append(LineString((coords - origin) * scale))
    walk = union_all(protected)
    min_area = max((b.area for b in blocks), default=0.) * MIN_BLOCK_AREA_FRACTION
    area = union_all([b for b in blocks if b.area >= min_area or b.intersects(walk)])
    # No buffers for detached stubs, isolated feasible nodes or alternative transit stops.
    uncovered = walk.difference(area)
    if not uncovered.is_empty:
        area = union_all([area, uncovered.buffer(DISPLAY_STROKE_M, quad_segs=2)])
    if area.is_empty:
        # A parking-based network prism can admit POIs even without a closed street block.
        return Polygon()
    # Protect boundary contacts against rounding on conversion back to lon/lat.
    area = area.buffer(0.001, quad_segs=1, join_style="mitre")
    return affine_transform(area, [1/scale[0], 0, 0, 1/scale[1], *origin])
