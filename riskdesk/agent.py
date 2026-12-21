"""Provider-agnostic agent loop.

A provider implements complete(system, messages, tools) and returns either
{"tool_calls": [{"id","name","args"}, ...], "text": optional} to request tool
executions, or {"text": "..."} as the final answer.

- MockProvider is deterministic and needs no network or API key, so a fresh
  clone demos end to end.
- AnthropicProvider talks to the Claude Messages API when
  RISKDESK_PROVIDER=anthropic and ANTHROPIC_API_KEY is set.
"""
import json
import os
import re
import urllib.error
import urllib.request

from .broker import ToolError

MAX_STEPS = 8

HELP = ("I investigate monitoring alerts with read-only tools and draft reports "
        "for human review.\n\n"
        "Try: *review alert A-101*, *sweep the open alerts*, or *status report*.")

DESIGNER_HELP = ("Describe a workflow you run by hand — who does what, in what "
                 "order, how often — and I will draft it as a reusable SOP. "
                 "You review the draft, then save it as a skill and schedule "
                 "it as a routine.")


class MockProvider:
    """Scripted, stateless policy: inspect the transcript, decide the next tool.

    It follows the same SOP a real model is prompted with — fetch the alert,
    pull quotes, run the deterministic check, then write the report — so the
    keyless demo exercises the exact same loop, broker, audit and UI paths.
    """

    name = "mock"

    def complete(self, system, messages, tools):
        available = [t["name"] for t in tools]
        called = set()
        results = {}
        for m in messages:
            if m["role"] == "assistant":
                for tc in m.get("tool_calls") or []:
                    called.add(tc["name"])
            elif m["role"] == "tool":
                try:
                    results[m["name"]] = json.loads(m["content"])
                except Exception:
                    results[m["name"]] = {"raw": m["content"]}
        user_text = ""
        for m in messages:
            if m["role"] == "user":
                user_text = m["content"]
                break
        if not available:
            # A bot with no tools is a drafter: turn the described workflow
            # into an SOP draft for the human to approve.
            return {"text": self._draft_sop(user_text)}
        clean = {k: v for k, v in results.items()
                 if not (isinstance(v, dict) and "error" in v)}
        nxt = self._next_call(available, called, clean, user_text)
        if nxt:
            return {"tool_calls": [nxt]}
        return {"text": self._final(clean)}

    # --- policy ---

    def _next_call(self, available, called, results, user_text):
        text = user_text.lower()
        m = re.search(r"(?<![A-Za-z0-9])([Aa]-\d+)(?!\d)", user_text)
        alert_id = m.group(1).upper() if m else None
        symbol = self._symbol(results, user_text)
        wants_work = alert_id or symbol or any(
            k in text for k in ("alert", "review", "check", "sweep",
                                "report", "status", "open", "investigate",
                                "告警", "预警", "警报", "检查", "复核", "审查",
                                "调查", "报告", "状态", "扫一遍", "过一遍",
                                "看看", "看一下"))
        if not wants_work:
            return None

        def call(name, args):
            return {"id": "call_%d" % (len(called) + 1), "name": name, "args": args}

        if alert_id and "alerts_get" in available and "alerts_get" not in called:
            return call("alerts_get", {"alert_id": alert_id})
        if not alert_id and "alerts_list_open" in available \
                and "alerts_list_open" not in called and not symbol:
            return call("alerts_list_open", {})
        if "alerts_get" in available and "alerts_get" not in called \
                and results.get("alerts_list_open", {}).get("alerts"):
            top = self._top_alert(results["alerts_list_open"]["alerts"])
            if top:
                return call("alerts_get", {"alert_id": top["id"]})
        if symbol:
            if "market_quotes" in available and "market_quotes" not in called:
                return call("market_quotes", {"symbol": symbol})
            if "risk_deviation_check" in available and "risk_deviation_check" not in called:
                return call("risk_deviation_check", {"symbol": symbol})
        if "metrics_summary" in available and "metrics_summary" not in called:
            return call("metrics_summary", {})
        return None

    @staticmethod
    def _top_alert(alerts):
        rank = {"high": 0, "medium": 1, "low": 2}
        ordered = sorted(alerts, key=lambda a: rank.get(a.get("severity"), 9))
        return ordered[0] if ordered else None

    def _symbol(self, results, user_text):
        a = results.get("alerts_get")
        if isinstance(a, dict) and a.get("symbol"):
            return a["symbol"]
        listing = results.get("alerts_list_open")
        if isinstance(listing, dict) and listing.get("alerts"):
            top = self._top_alert(listing["alerts"])
            if top:
                return top.get("symbol")
        stop = {"THE", "AND", "FOR", "ALERT", "REVIEW", "OPEN", "ALL", "SOP"}
        for tok in re.findall(r"\b[A-Z]{3,6}\b", user_text):
            if tok not in stop:
                return tok
        return None

    # --- report writers ---

    def _final(self, results):
        if "risk_deviation_check" in results:
            return self._signal_report(results)
        if "metrics_summary" in results:
            return self._ops_report(results)
        if "alerts_list_open" in results:
            return self._alerts_summary(results)
        if "alerts_get" in results:
            a = results["alerts_get"]
            return ("Fetched **%s** (%s, %s severity). This bot has no market-data "
                    "tools to go deeper." % (a["id"], a.get("symbol", "?"),
                                             a.get("severity", "?")))
        return HELP

    @staticmethod
    def _draft_sop(user_text):
        text = user_text.strip()
        if len(text) < 10:
            return DESIGNER_HELP
        parts = [p.strip(" -•\t") for p in
                 re.split(r"[。；;！!？?\n]|(?<=[a-zA-Z0-9)])\.\s+", text)
                 if p and p.strip(" -•\t")]
        cadence = "on demand"
        lowered = text.lower()
        for pat, label in [("每天", "daily"), ("每日", "daily"), ("daily", "daily"),
                           ("每周", "weekly"), ("weekly", "weekly"),
                           ("每小时", "hourly"), ("hourly", "hourly"),
                           ("每月", "monthly"), ("monthly", "monthly")]:
            if pat in lowered:
                cadence = label
                break
        title = parts[0][:40] if parts else "Untitled workflow"
        steps = parts if len(parts) > 1 else [text]
        lines = ["## SOP draft: %s" % title, "",
                 "**Cadence**: %s · **Status**: draft — pending human approval" % cadence,
                 "", "### Steps"]
        for i, p in enumerate(steps, 1):
            lines.append("%d. %s" % (i, p))
        lines += ["", "### Before sign-off",
                  "- [ ] Steps are in the right order and nothing is missing",
                  "- [ ] Each step names the data it needs and where it comes from",
                  "- [ ] The failure path is defined (who to tell, what to do)",
                  "",
                  "*If this looks right, use **Save as skill** below; attach the "
                  "skill to a bot, then **Schedule as routine** if it runs on a "
                  "cadence. Nothing is saved until you approve it.*"]
        return "\n".join(lines)

    @staticmethod
    def _signal_report(results):
        check = results["risk_deviation_check"]
        alert = results.get("alerts_get")
        lines = ["## Signal review: %s" % check["symbol"], ""]
        if alert:
            lines.append("**Alert**: %s — %s (severity: %s), raised %s"
                         % (alert["id"], alert["type"], alert["severity"],
                            alert["raised_at"]))
            lines.append("")
        lines.append("**Consensus price** (median of %d sources): **%.2f** · band: ±%.1f%%"
                      % (len(check["sources"]), check["median"], check["threshold_pct"]))
        lines += ["", "| Source | Price | Deviation |", "|---|---|---|"]
        for s in check["sources"]:
            lines.append("| %s | %.2f | %+.2f%% |"
                         % (s["source"], s["price"], s["deviation_pct"]))
        lines.append("")
        if check["flagged"]:
            flags = ", ".join("`%s` at **%+.2f%%**" % (f["source"], f["deviation_pct"])
                              for f in check["flagged"])
            lines += [
                "**Out of band**: %s." % flags, "",
                "### Assessment",
                "The remaining sources agree closely, so the consensus is sound and the "
                "divergence is isolated — a pattern consistent with a stale or faulty "
                "upstream feed rather than a genuine market move.", "",
                "### Human review required",
                "- [ ] Confirm feed health for the flagged source(s)",
                "- [ ] Check for venue incidents or maintenance windows",
                "- [ ] If confirmed faulty, propose excluding the feed from consensus until it recovers",
                "- [ ] Record the decision against alert %s" % (alert["id"] if alert else "—"),
            ]
        else:
            lines += [
                "All sources sit inside the band — no divergence to act on.", "",
                "### Human review required",
                "- [ ] Confirm the alert can be closed as a false positive",
                "- [ ] Note the trigger for threshold review",
            ]
        lines += ["", "*Every figure above comes from a logged, read-only tool call — "
                      "see the Audit log tab.*"]
        return "\n".join(lines)

    @staticmethod
    def _ops_report(results):
        m = results["metrics_summary"]
        lines = ["## Operations report", "",
                 "**Open alerts**: %d · **closed in the last 7 days**: %d"
                 % (m["alerts_open"], m["alerts_closed_7d"]),
                 "", "| Pipeline | Status | Lag |", "|---|---|---|"]
        for p in m["pipelines"]:
            lines.append("| %s | %s | %ss |" % (p["name"], p["status"], p["lag_s"]))
        listing = results.get("alerts_list_open")
        if listing and listing.get("alerts"):
            lines += ["", "### Open alerts"]
            for a in listing["alerts"]:
                lines.append("- **%s** · %s · %s severity — %s"
                             % (a["id"], a["symbol"], a["severity"], a["summary"]))
        lines += ["", "### Human review required",
                  "- [ ] Acknowledge degraded pipelines, if any",
                  "- [ ] Assign owners to open high-severity alerts"]
        return "\n".join(lines)

    @staticmethod
    def _alerts_summary(results):
        alerts = results["alerts_list_open"]["alerts"]
        if not alerts:
            return "No open alerts right now."
        lines = ["## Open alerts", ""]
        for a in alerts:
            lines.append("- **%s** · %s · %s severity — %s"
                         % (a["id"], a["symbol"], a["severity"], a["summary"]))
        lines += ["", "Tell me which one to review (e.g. *review %s*)." % alerts[0]["id"]]
        return "\n".join(lines)


class AnthropicProvider:
    """Minimal Claude Messages API client (stdlib only)."""

    name = "anthropic"
    url = "https://api.anthropic.com/v1/messages"

    def __init__(self):
        self.key = os.environ.get("ANTHROPIC_API_KEY", "")
        self.model = os.environ.get("RISKDESK_MODEL", "claude-sonnet-5-5")
        if not self.key:
            raise RuntimeError("RISKDESK_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set")

    def complete(self, system, messages, tools):
        payload = {
            "model": self.model,
            "max_tokens": 2000,
            "system": system,
            "messages": self._convert(messages),
            "tools": [{"name": t["name"], "description": t["description"],
                       "input_schema": t["parameters"]} for t in tools],
        }
        req = urllib.request.Request(
            self.url, data=json.dumps(payload).encode("utf-8"),
            headers={"content-type": "application/json",
                     "x-api-key": self.key,
                     "anthropic-version": "2023-06-01"})
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")[:500]
            raise RuntimeError("Claude API error %s: %s" % (exc.code, body))
        text = "".join(b.get("text", "") for b in data["content"] if b["type"] == "text")
        calls = [{"id": b["id"], "name": b["name"], "args": b.get("input") or {}}
                 for b in data["content"] if b["type"] == "tool_use"]
        if calls:
            return {"tool_calls": calls, "text": text}
        return {"text": text}

    @staticmethod
    def _convert(messages):
        out = []
        for m in messages:
            if m["role"] == "user":
                out.append({"role": "user",
                            "content": [{"type": "text", "text": m["content"]}]})
            elif m["role"] == "assistant":
                blocks = []
                if m.get("content"):
                    blocks.append({"type": "text", "text": m["content"]})
                for tc in m.get("tool_calls") or []:
                    blocks.append({"type": "tool_use", "id": tc["id"],
                                   "name": tc["name"], "input": tc.get("args") or {}})
                out.append({"role": "assistant", "content": blocks})
            elif m["role"] == "tool":
                block = {"type": "tool_result", "tool_use_id": m["id"],
                         "content": m["content"]}
                if out and out[-1]["role"] == "user" \
                        and out[-1]["content"][0].get("type") == "tool_result":
                    out[-1]["content"].append(block)
                else:
                    out.append({"role": "user", "content": [block]})
        return out


PRESETS = {
    "deepseek": {"base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat"},
    "glm": {"base_url": "https://open.bigmodel.cn/api/paas/v4", "model": "glm-4-flash"},
}


class OpenAICompatProvider:
    """OpenAI-compatible chat-completions client (DeepSeek, GLM, Ollama, ...).

    Anything that speaks the /chat/completions dialect works: pick a preset
    via RISKDESK_PROVIDER=deepseek|glm, or RISKDESK_PROVIDER=openai with
    RISKDESK_BASE_URL and RISKDESK_MODEL. The key comes from RISKDESK_API_KEY.
    """

    name = "openai-compat"

    def __init__(self, base_url, model, key):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.key = key
        if not self.key:
            raise RuntimeError("RISKDESK_API_KEY is not set")

    def complete(self, system, messages, tools):
        payload = {
            "model": self.model,
            "max_tokens": 2000,
            "messages": [{"role": "system", "content": system}] + self._convert(messages),
        }
        if tools:
            payload["tools"] = [{"type": "function", "function": {
                "name": t["name"], "description": t["description"],
                "parameters": t["parameters"]}} for t in tools]
        req = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"content-type": "application/json",
                     "authorization": "Bearer " + self.key})
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")[:500]
            raise RuntimeError("API error %s: %s" % (exc.code, body))
        msg = data["choices"][0]["message"]
        calls = []
        for tc in msg.get("tool_calls") or []:
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
            except ValueError:
                args = {}
            calls.append({"id": tc.get("id") or "call_%d" % (len(calls) + 1),
                          "name": tc["function"]["name"], "args": args})
        if calls:
            return {"tool_calls": calls, "text": msg.get("content") or ""}
        return {"text": msg.get("content") or ""}

    @staticmethod
    def _convert(messages):
        out = []
        for m in messages:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["content"]})
            elif m["role"] == "assistant":
                entry = {"role": "assistant", "content": m.get("content") or None}
                if m.get("tool_calls"):
                    entry["tool_calls"] = [
                        {"id": tc["id"], "type": "function",
                         "function": {"name": tc["name"],
                                      "arguments": json.dumps(tc.get("args") or {})}}
                        for tc in m["tool_calls"]]
                out.append(entry)
            elif m["role"] == "tool":
                out.append({"role": "tool", "tool_call_id": m["id"],
                            "content": m["content"]})
        return out


def get_provider():
    p = os.environ.get("RISKDESK_PROVIDER", "").lower()
    if p == "anthropic":
        return AnthropicProvider()
    if p in PRESETS or p == "openai":
        preset = PRESETS.get(p, {})
        base = os.environ.get("RISKDESK_BASE_URL", preset.get("base_url", ""))
        model = os.environ.get("RISKDESK_MODEL", preset.get("model", ""))
        if not base or not model:
            raise RuntimeError(
                "RISKDESK_PROVIDER=openai needs RISKDESK_BASE_URL and RISKDESK_MODEL")
        return OpenAICompatProvider(base, model,
                                    os.environ.get("RISKDESK_API_KEY", ""))
    return MockProvider()


def run_agent(store, broker, workspace_id, bot, user, prompt, provider=None):
    """Run one bot turn; returns the event list (tool calls, results, final)."""
    provider = provider or get_provider()
    skill_text = ""
    for name in bot.get("skills", []):
        s = store.skill(name)
        if s:
            skill_text += "\n\n## Skill: %s\n%s" % (s["title"], s["content"])
    system = (bot["system_prompt"]
              + "\n\nOperating rules: your tools are read-only; never claim an action "
                "you did not take; every conclusion must cite the tool evidence it "
                "rests on; when an available tool can settle a question, call it "
                "before concluding — do not hand back work a tool call could do "
                "now; answer in the user's language; end investigations with a "
                "human-review checklist — a person makes the final call."
              + skill_text)
    messages = [{"role": "user", "content": prompt}]
    events = []
    for _ in range(MAX_STEPS):
        resp = provider.complete(system, messages, broker.specs_for(bot))
        calls = resp.get("tool_calls") or []
        if not calls:
            events.append({"type": "final", "content": resp.get("text", "")})
            return events
        messages.append({"role": "assistant", "content": resp.get("text", ""),
                         "tool_calls": calls})
        for i, tc in enumerate(calls):
            tc.setdefault("id", "call_%d_%d" % (len(messages), i))
            events.append({"type": "tool_call", "name": tc["name"], "args": tc["args"]})
            try:
                result = broker.execute(workspace_id, user, bot, tc["name"], tc["args"])
                ok, content = True, json.dumps(result, default=str)
            except ToolError as exc:
                ok, content = False, json.dumps({"error": str(exc)})
            events.append({"type": "tool_result", "name": tc["name"],
                           "ok": ok, "content": content})
            messages.append({"role": "tool", "id": tc["id"], "name": tc["name"],
                             "content": content})
    events.append({"type": "final",
                   "content": "(stopped at the step limit — partial findings above)"})
    return events
