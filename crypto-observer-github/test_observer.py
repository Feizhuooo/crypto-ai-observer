import unittest
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import time

from observer import WATCHLIST, demo, run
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

    def test_one_missing_market_preserves_other_results(self):
        def market(primary, confirmation, **_):
            if primary == "QQQ-USDT-SWAP":
                raise ValueError("missing")
            return demo(time.time(), primary, confirmation)

        with TemporaryDirectory() as folder, patch("observer.ROOT", Path(folder)), \
                patch("observer.snapshot", side_effect=market), patch("builtins.print"):
            run(SimpleNamespace(demo=False, ai=False, send=False))
            db = sqlite3.connect(Path(folder) / "data" / "btc.sqlite")
            try:
                rows = dict(db.execute("SELECT instrument, signal FROM reports"))
            finally:
                db.close()
        self.assertEqual(set(rows), {primary for _, primary, _ in WATCHLIST})
        self.assertIsNone(rows["QQQ-USDT-SWAP"])
        self.assertEqual(sum(value == "观望" for value in rows.values()), len(WATCHLIST) - 1)

