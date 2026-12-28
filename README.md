# RiskDesk

[![checks](https://github.com/susuuss/riskdesk/actions/workflows/check.yml/badge.svg)](https://github.com/susuuss/riskdesk/actions/workflows/check.yml)

A compact, self-hosted **AI-agent platform** — the pattern used inside
regulated financial firms, small enough to read in an afternoon:

- **Bots** you create in the UI: a system prompt, a tool allowlist, and skills
- **Tool broker**: the *only* component with data access — the model sees tool
  schemas, never credentials or connection details
- **Per-user audit trail**: every tool call (denials included) is logged under
  the identity of the human user whose request triggered it
- **Workspaces**: bots, artifacts and audit are isolated per workspace
- **Skills**: reusable markdown SOPs loaded into a bot's context
- **Routines**: scheduled bot runs whose reports land in **Artifacts**
- **Workflow capture**: describe a manual process to the Workflow Designer
  bot; it drafts an SOP — *you* approve it into a skill and schedule it as a
  routine. The AI drafts, a human clicks save.
- **Human review by design**: bots only read and draft; every investigation
  ends with a checklist for a person to act on

It ships with a **deterministic mock provider**, so a fresh clone demos the
whole platform end to end **with no API key and no network**. Point it at the
Claude API with one environment variable when you want a real model.

![An alert investigation in RiskDesk: logged tool calls, a deterministic deviation check, and a report that ends in a human-review checklist](docs/screenshots/chat.png)

## Quickstart

```bash
pip install -r requirements.txt
python run.py
# open http://127.0.0.1:8787
```

Then try, in the chat: `Review alert A-101` — and watch the **Audit log** tab
while you do.

To use a real model instead of the mock provider, pick any of:

```bash
# Claude
export RISKDESK_PROVIDER=anthropic
export ANTHROPIC_API_KEY=sk-ant-...   # never stored, never logged
python run.py

# DeepSeek / GLM (OpenAI-compatible presets)
export RISKDESK_PROVIDER=deepseek     # or: glm
export RISKDESK_API_KEY=...
python run.py

# Any other OpenAI-compatible endpoint (Ollama, OpenRouter, vLLM, ...)
export RISKDESK_PROVIDER=openai
export RISKDESK_BASE_URL=http://localhost:11434/v1
export RISKDESK_MODEL=qwen2.5
export RISKDESK_API_KEY=ollama        # whatever the endpoint expects
python run.py
```

Override the preset model with `RISKDESK_MODEL` (e.g. `glm-4.5-flash`,
`deepseek-reasoner`).

## The demo scenario

The seeded workspace is a market-monitoring desk. A price-deviation alert
(`A-101`) is open because one reference source quotes `NEOX` at 110.00 while
the other four agree around 101. Ask the **Signal Review Bot** to look at it
and it will:

1. fetch the alert,
2. pull quotes from every reference source,
3. run a deterministic **median-deviation check** (consensus = median, never a
   single source),
4. attribute the cause (one feed out of band + the rest tight → faulty feed,
   not a market move), and
5. draft a report that ends in a **human-review checklist** — the bot never
   closes alerts or changes configuration itself.

Each of those steps is a separate, permission-checked, logged tool call.

![The audit log: every tool call recorded under the identity of the human or routine that triggered it](docs/screenshots/audit.png)

## From a described workflow to an automated one

The second loop RiskDesk demonstrates: turning tribal knowledge into platform
assets.

1. Tell the **Workflow Designer** bot how you do something by hand
   (*"Every morning I go through open alerts, check quote sources for the
   high-severity ones, and post a summary to the team"*).
2. It answers with a structured **SOP draft** — cadence, numbered steps, a
   sign-off checklist.
3. You click **Save as skill** (the draft becomes a reusable SOP), attach the
   skill to a bot, then **Schedule as routine** to put it on a cadence.
4. From then on the routine runs automatically, reports land in Artifacts,
   and your job becomes reviewing instead of doing.

The model never writes platform configuration itself: drafts become skills
and routines only when a human approves them, and each approved save is
audited under that human's identity.

![Artifacts: scheduled routine runs deliver review-ready reports to one shelf](docs/screenshots/artifacts.png)

## Architecture

```
Browser UI ──► FastAPI ──► Agent loop ──► Provider (mock │ Claude API)
                              │ tool_use
                              ▼
                         Tool broker ──► permission check ──► audit log
                              │
                              ▼
                 read-only connectors (quotes, alerts, metrics)

              Routine scheduler ──► agent loop ──► Artifacts
```

- `riskdesk/broker.py` — tool registry, per-bot allowlist enforcement, audit
- `riskdesk/agent.py` — provider-agnostic loop; mock + Claude providers
- `riskdesk/tools_builtin.py` — read-only demo connectors (CSV/JSON-backed)
- `riskdesk/scheduler.py` — tiny cron for routines
- `riskdesk/app.py` + `static/` — JSON API and the zero-build single-page UI
- `riskdesk/store.py` — SQLite, stdlib only

## Design principles

These are the properties the platform exists to demonstrate:

1. **The model never holds credentials.** Connectors run inside the broker
   process; the model receives tool names and JSON schemas, nothing else.
2. **Permissions are per bot, enforced centrally.** A bot calling outside its
   allowlist is denied by the broker — and the denial is audited too.
3. **Every tool call carries the triggering user's identity.** The audit log
   answers "who made the platform touch what, when" in one query.
4. **Deterministic checks stay separate from model narrative.** The deviation
   check is plain arithmetic with tests; the model may only cite it, not
   compute it.
5. **The platform drafts, humans decide.** Tools are read-only, drafts become
   skills and routines only on human approval, and every investigation ends
   in a human-review checklist.

## Extending it

![Tools & skills: the broker's read-only tool registry and reusable SOPs](docs/screenshots/tools.png)

- **New tool**: register one function in `riskdesk/tools_builtin.py` (name,
  description, JSON schema, callable). It immediately appears in the bot
  builder and the Tools tab.
- **New bot**: click **+ New** in the UI — pick its tools and skills.
- **New skill**: approve one from a Workflow Designer draft, drop a markdown
  SOP in `skills/` and register it in `riskdesk/seed.py`, or insert via the
  store.
- **New provider**: implement `complete(system, messages, tools)` in
  `riskdesk/agent.py`.

## Tests

```bash
python -m unittest discover -s tests -v   # stdlib only, no install needed
```

Covered: the deviation math, broker permission enforcement + audit (incl.
workspace isolation), the full mock agent chain end to end, and the workflow
designer's drafting path.

## Honest limitations

This is a reference implementation, deliberately small: identity is a
dropdown, not SSO; tool execution is in-process, not sandboxed; there is no
streaming; the mock provider follows a fixed SOP. The boundaries where a
production deployment would harden each of these are marked in the module
docstrings. All data is synthetic and all thresholds are demo values.

## License

MIT © 2026 Susi Zhu
