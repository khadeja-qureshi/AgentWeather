import importlib.util
import unittest


@unittest.skipUnless(importlib.util.find_spec("langgraph"),"Install pipeline.in for graph test")
class GraphTest(unittest.TestCase):
    def test_shared_state(self):
        from src24.graph import build
        logs = []
        graph = build(lambda s:dict(forecast=[1],reason="model"),
                      lambda s:dict(alerts=s["forecast"],reason="rules"),
                      lambda s:dict(report=str(s["alerts"]),reason="cached",status="skipped"),
                      lambda s:dict(retrain=True,reason="test threshold"),logs.append)
        state = graph.invoke(dict(run_id="test",city="example",previous={}))
        self.assertEqual(state["report"],"[1]")
        self.assertTrue(state["retrain"])
        self.assertEqual(len(logs),4)
