import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from riskdesk.broker import ToolBroker, ToolError  # noqa: E402
from riskdesk.store import Store  # noqa: E402
from riskdesk.tools_builtin import register_builtin  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


class BrokerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, "t.db"))
        self.broker = ToolBroker(self.store)
        register_builtin(self.broker, DATA)
        self.bot = {"name": "limited", "tools": ["alerts_list_open"]}

    def tearDown(self):
        self.tmp.cleanup()

    def test_permission_denied_is_audited(self):
        with self.assertRaises(ToolError):
            self.broker.execute("ws1", "analyst.a", self.bot,
                                "risk_deviation_check", {"symbol": "NEOX"})
        rows = self.store.audit("ws1")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["ok"], 0)
        self.assertIn("not permitted", rows[0]["detail"])
        self.assertEqual(rows[0]["user"], "analyst.a")

    def test_unknown_tool(self):
        with self.assertRaises(ToolError):
            self.broker.execute("ws1", "analyst.a", self.bot, "drop_tables", {})

    def test_allowed_call_audited_with_user(self):
        result = self.broker.execute("ws1", "analyst.b", self.bot,
                                     "alerts_list_open", {})
        self.assertIn("alerts", result)
        rows = self.store.audit("ws1")
        self.assertEqual(rows[0]["ok"], 1)
        self.assertEqual(rows[0]["user"], "analyst.b")
        self.assertEqual(rows[0]["tool"], "alerts_list_open")

    def test_workspace_isolation_of_audit(self):
        self.broker.execute("ws1", "analyst.b", self.bot, "alerts_list_open", {})
        self.assertEqual(self.store.audit("ws2"), [])


if __name__ == "__main__":
    unittest.main()
