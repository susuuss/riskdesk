import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from riskdesk.agent import (AnthropicProvider, MockProvider,  # noqa: E402
                            OpenAICompatProvider, get_provider)


class ProviderSelectionTest(unittest.TestCase):
    def setUp(self):
        self._saved = {k: os.environ.get(k) for k in
                       ("RISKDESK_PROVIDER", "RISKDESK_API_KEY",
                        "RISKDESK_BASE_URL", "RISKDESK_MODEL", "ANTHROPIC_API_KEY")}

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_default_is_mock(self):
        os.environ.pop("RISKDESK_PROVIDER", None)
        self.assertIsInstance(get_provider(), MockProvider)

    def test_deepseek_preset(self):
        os.environ["RISKDESK_PROVIDER"] = "deepseek"
        os.environ["RISKDESK_API_KEY"] = "test-key"
        os.environ.pop("RISKDESK_MODEL", None)
        p = get_provider()
        self.assertIsInstance(p, OpenAICompatProvider)
        self.assertEqual(p.model, "deepseek-chat")
        self.assertTrue(p.base_url.startswith("https://api.deepseek.com"))

    def test_glm_preset(self):
        os.environ["RISKDESK_PROVIDER"] = "glm"
        os.environ["RISKDESK_API_KEY"] = "test-key"
        os.environ.pop("RISKDESK_MODEL", None)
        p = get_provider()
        self.assertEqual(p.model, "glm-4-flash")

    def test_compat_requires_key(self):
        os.environ["RISKDESK_PROVIDER"] = "deepseek"
        os.environ.pop("RISKDESK_API_KEY", None)
        with self.assertRaises(RuntimeError):
            get_provider()


class MessageTranslationTest(unittest.TestCase):
    """The internal transcript must round-trip into each wire format."""

    MESSAGES = [
        {"role": "user", "content": "review alert A-101"},
        {"role": "assistant", "content": "",
         "tool_calls": [{"id": "c1", "name": "alerts_get",
                         "args": {"alert_id": "A-101"}}]},
        {"role": "tool", "id": "c1", "name": "alerts_get",
         "content": "{\"id\": \"A-101\"}"},
        {"role": "tool", "id": "c2", "name": "market_quotes",
         "content": "{\"symbol\": \"NEOX\"}"},
    ]

    def test_openai_compat_shape(self):
        out = OpenAICompatProvider._convert(self.MESSAGES)
        self.assertEqual(out[0], {"role": "user", "content": "review alert A-101"})
        self.assertEqual(out[1]["tool_calls"][0]["function"]["name"], "alerts_get")
        self.assertEqual(
            json.loads(out[1]["tool_calls"][0]["function"]["arguments"]),
            {"alert_id": "A-101"})
        self.assertEqual(out[2]["role"], "tool")
        self.assertEqual(out[2]["tool_call_id"], "c1")

    def test_anthropic_merges_consecutive_tool_results(self):
        out = AnthropicProvider._convert(self.MESSAGES)
        # user, assistant(tool_use), then ONE user turn holding both results
        self.assertEqual(len(out), 3)
        self.assertEqual(out[2]["role"], "user")
        self.assertEqual([b["type"] for b in out[2]["content"]],
                         ["tool_result", "tool_result"])


if __name__ == "__main__":
    unittest.main()
