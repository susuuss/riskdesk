import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from riskdesk.agent import MockProvider, run_agent  # noqa: E402
from riskdesk.broker import ToolBroker  # noqa: E402
from riskdesk.store import Store  # noqa: E402
from riskdesk.tools_builtin import register_builtin  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


class MockAgentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, "t.db"))
        self.broker = ToolBroker(self.store)
        register_builtin(self.broker, DATA)

    def tearDown(self):
        self.tmp.cleanup()

    def _bot(self, tools):
        bid = self.store.add_bot("ws", "T", "You review alerts.", tools=tools)
        return self.store.bot(bid)

    def test_signal_review_chain(self):
        bot = self._bot(["alerts_list_open", "alerts_get",
                         "market_quotes", "risk_deviation_check"])
        events = run_agent(self.store, self.broker, "ws", bot, "analyst.a",
                           "Please review alert A-101", provider=MockProvider())
        names = [e["name"] for e in events if e["type"] == "tool_call"]
        self.assertEqual(names, ["alerts_get", "market_quotes", "risk_deviation_check"])
        final = events[-1]
        self.assertEqual(final["type"], "final")
        self.assertIn("Signal review: NEOX", final["content"])
        self.assertIn("castle", final["content"])
        self.assertIn("Human review required", final["content"])
        rows = self.store.audit("ws")
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["user"] == "analyst.a" for r in rows))

    def test_sweep_uses_list_then_most_severe(self):
        bot = self._bot(["alerts_list_open", "alerts_get",
                         "market_quotes", "risk_deviation_check"])
        events = run_agent(self.store, self.broker, "ws", bot, "routine:sweep",
                           "Sweep the open alerts and review the most severe one.",
                           provider=MockProvider())
        names = [e["name"] for e in events if e["type"] == "tool_call"]
        self.assertEqual(names[0], "alerts_list_open")
        self.assertIn("risk_deviation_check", names)
        self.assertIn("Signal review: NEOX", events[-1]["content"])

    def test_ops_report(self):
        bot = self._bot(["metrics_summary", "alerts_list_open"])
        events = run_agent(self.store, self.broker, "ws", bot, "ops.lead",
                           "status report", provider=MockProvider())
        self.assertIn("Operations report", events[-1]["content"])

    def test_greeting_needs_no_tools(self):
        bot = self._bot(["alerts_list_open"])
        events = run_agent(self.store, self.broker, "ws", bot, "analyst.a",
                           "hi", provider=MockProvider())
        self.assertEqual([e for e in events if e["type"] == "tool_call"], [])
        self.assertEqual(events[-1]["type"], "final")

    def test_denied_tool_shows_in_events_not_crash(self):
        # bot asks for a review but lacks the market tools: loop must finish
        bot = self._bot(["alerts_get"])
        events = run_agent(self.store, self.broker, "ws", bot, "analyst.a",
                           "review alert A-101", provider=MockProvider())
        self.assertEqual(events[-1]["type"], "final")

    def test_designer_drafts_sop_without_tools(self):
        # a bot with no tools is a drafter: described workflow -> SOP draft
        bot = self._bot([])
        events = run_agent(self.store, self.broker, "ws", bot, "analyst.a",
                           "每天早上过一遍未结告警。高危的查报价源。写小结发给组里。",
                           provider=MockProvider())
        self.assertEqual([e for e in events if e["type"] == "tool_call"], [])
        final = events[-1]["content"]
        self.assertIn("SOP draft", final)
        self.assertIn("1.", final)
        self.assertIn("3.", final)
        self.assertIn("daily", final)      # cadence detected from 每天
        self.assertIn("Before sign-off", final)

    def test_designer_short_input_gets_help(self):
        bot = self._bot([])
        events = run_agent(self.store, self.broker, "ws", bot, "analyst.a",
                           "hi", provider=MockProvider())
        self.assertIn("Describe a workflow", events[-1]["content"])


if __name__ == "__main__":
    unittest.main()
