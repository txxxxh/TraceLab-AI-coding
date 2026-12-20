import networkx as nx
from itertools import islice

SAMPLE = dict(nodes=["a","b","c"], edges=[["a","b",3],["a","b",1]], sources=["a"], mode="positive")
EXPECTED = {"a":0,"b":1}

class RoutingChecks(unittest.TestCase):
    def test_parallel(self):
        g = nx.MultiDiGraph()
        g.add_weighted_edges_from([(0,"a",5),(0,"a",1),("b","a",2),("a",3,0)])
        self.assertEqual(nx.multi_source_dijkstra_path_length(g,[0,"b"],cutoff=1),{0:0,"b":0,"a":1,3:1})

    def test_direction(self):
        g = nx.path_graph(2000, create_using=nx.DiGraph)
        self.assertEqual(nx.bidirectional_shortest_path(g,0,1999),list(range(2000)))
        with self.assertRaises(nx.NetworkXNoPath):
            nx.bidirectional_shortest_path(g,4,1)

    def test_cycle(self):
        g = nx.DiGraph()
        g.add_weighted_edges_from([(0,1,-2),(1,2,3),(2,1,-3),(3,3,-1)])
        self.assertEqual(nx.single_source_bellman_ford_path_length(g,0),{0:0,1:-2,2:1})
        g[2][1]["weight"] = -4
        for flag in [False,True]:
            with self.assertRaises(nx.NetworkXUnbounded):
                nx.bellman_ford_predecessor_and_distance(g,0,heuristic=flag)

    def test_lazy(self):
        g = nx.DiGraph()
        for i in range(24):
            for side in ["a","b"]:
                g.add_edge(i,(i,side))
                g.add_edge((i,side),i+1)
        paths = list(islice(nx.all_shortest_paths(g,0,24),3))
        self.assertEqual(len(set(map(tuple,paths))),3)
        self.assertTrue(all(len(p)==49 and nx.is_simple_path(g,p) for p in paths))

    def test_budget(self):
        g = nx.path_graph(4000,create_using=nx.DiGraph)
        seen = []
        def cost(u,v,data):
            seen.append(u)
            return None if u==7 else 1
        self.assertEqual(nx.dijkstra_path_length(g,0,4,weight=cost),4)
        self.assertTrue(4 <= len(seen) <= 8)
        self.assertNotIn(8,nx.single_source_dijkstra_path_length(g,0,weight=cost))
