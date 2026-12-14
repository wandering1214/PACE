"""Offline two-anchor experiment on a synthetic directed walking network."""
from types import SimpleNamespace

import networkx as nx
import numpy as np
import pandas as pd
from shapely.geometry import Point
from sklearn.neighbors import BallTree

from network_ppa import anchored_ppa
from transport_modes import speed_ms


def make_example():
    """Return the calculator, directed graph and named points used by the regression tests."""
    # O -> A -> B -> D; X rejoins at B and Y continues directly to D.
    # F is a forward-only dead end, R can reach D but is unreachable from O.
    graph = nx.MultiDiGraph()
    positions = {"O": (0, 0), "A": (1, 0), "B": (3, 0), "D": (4, 0),
                 "X": (2, 1), "Y": (2, -1), "F": (2, 0), "R": (3, -1)}
    points = {key: Point(118 + x / 100000, 32 + y / 100000)
                   for key, (x, y) in positions.items()}
    for name, pt in points.items():
        graph.add_node(name, x=pt.x, y=pt.y)
    for u, v, sec in [('O','A',10), ('A','B',10), ('B','D',10),
                      ('A','X',40), ('A','X',8), ('X','B',8),
                      ('A','Y',12), ('Y','D',14), ('A','F',1), ('R','D',1)]:
        graph.add_edge(u, v, length=sec * speed_ms('walk'))
    ids = list(graph)
    xy = np.array([(graph.nodes[n]['x'], graph.nodes[n]['y']) for n in ids])
    index = {"node_ids": ids, "node_coords": xy,
             "node_tree_hav": BallTree(np.radians(xy[:, ::-1]), metric='haversine')}
    calc = SimpleNamespace(
        networks={'foot': graph}, mode_config={'walk': {'network':'foot'}}, transit_networks={},
        network_trees={}, poi_trees={}, _ensure_graph_spatial_index=lambda key: index,
    )
    poi_keys = ['X', 'Y', 'F', 'R']
    poi_xy = xy[[ids.index(n) for n in poi_keys]]
    table = pd.DataFrame({'name': poi_keys, 'category':['便利店;商场'] * len(poi_keys)})
    calc.poi_trees['shopping'] = (None, poi_xy, table)
    return calc, graph, points


def main():
    calc, _, points = make_example()
    sites = calc.poi_trees["shopping"][1]
    names = calc.poi_trees["shopping"][2]["name"]
    for seconds in (30, 36):
        result = anchored_ppa(calc, points["O"], points["D"], "walk", seconds / 60)
        times = result["prism"].poi_travel_seconds(sites)
        reachable = [name for name, t in zip(names, times) if t <= seconds + 1e-7]
        print(f"{seconds}s: {len(reachable)} reachable POIs {reachable}")


if __name__ == "__main__":
    main()
