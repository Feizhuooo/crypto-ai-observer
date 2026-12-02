import unittest
from observer import demo
from market import SPOT, analyze

class ObserverTest(unittest.TestCase):
    def setUp(self):
        self.now = 1800000000
        self.raw = demo(self.now)

    def test_flat(self):
        metrics, signal, _ = analyze(self.raw,self.now)
        self.assertEqual(signal,"观望")
        self.assertEqual(metrics[SPOT]["5m"]["atr"],1)
        self.assertEqual(metrics[SPOT]["5m"]["rsi"],50)

    def test_stale(self):
        with self.assertRaises(ValueError):
            analyze(self.raw,self.now+400)

    def test_gap(self):
        self.raw["candles"][SPOT]["5m"].pop(4)
        with self.assertRaises(ValueError):
            analyze(self.raw,self.now)

    def test_breakdown(self):
        self.raw["ticker"]["last"]=98
        self.assertEqual(analyze(self.raw,self.now)[1],"风险偏高")

