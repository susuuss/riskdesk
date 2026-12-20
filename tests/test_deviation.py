import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from riskdesk.broker import ToolBroker, ToolError  # noqa: E402
from riskdesk.store import Store  # noqa: E402
from riskdesk.tools_builtin import register_builtin  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


class DeviationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, "t.db"))
        self.broker = ToolBroker(self.store)
        register_builtin(self.broker, DATA)
        self.bot = {"name": "t", "tools": ["risk_deviation_check", "market_quotes"]}

    def tearDown(self):
        self.tmp.cleanup()

    def test_median_and_flag(self):
        r = self.broker.execute("ws", "tester", self.bot,
                                "risk_deviation_check", {"symbol": "NEOX"})
        self.assertAlmostEqual(r["median"], 101.0)
        self.assertEqual([f["source"] for f in r["flagged"]], ["castle"])
        self.assertAlmostEqual(r["flagged"][0]["deviation_pct"], 8.9109, places=4)

    def test_within_band(self):
        r = self.broker.execute("ws", "tester", self.bot,
                                "risk_deviation_check", {"symbol": "VLT"})
        self.assertEqual(r["flagged"], [])

    def test_unknown_symbol(self):
        with self.assertRaises(ToolError):
            self.broker.execute("ws", "tester", self.bot,
                                "market_quotes", {"symbol": "NOPE"})


if __name__ == "__main__":
    unittest.main()
