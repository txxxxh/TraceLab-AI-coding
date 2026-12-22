import networkx as nx

class Routing(unittest.TestCase):
    def test_reverse(self):
        graph = nx.DiGraph([(1,2),(2,3)])
        self.assertEqual(nx.single_target_shortest_path(graph,3,cutoff=1),{2:[2,3],3:[3]})

    def test_weight(self):
        graph = nx.DiGraph()
        graph.add_weighted_edges_from([(1,2,9),(1,3,1),(3,2,2)])
        self.assertEqual(nx.dijkstra_path(graph,1,2),[1,3,2])
