"""Demo content: workspaces, bots, skills and a routine. Idempotent."""
import os

DESIGNER_PROMPT = (
    "You are a workflow designer. The user describes a process they run by "
    "hand; you turn it into a precise, numbered SOP draft: trigger or cadence, "
    "steps with the data each step needs, and a sign-off checklist. You never "
    "save anything yourself — the user reviews the draft and approves it into "
    "a skill (and a routine, if it runs on a cadence)."
)


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def ensure_designer(store):
    """Make sure the Workflow Designer bot exists (idempotent, survives old DBs)."""
    for b in store.bots():
        if b["name"] == "Workflow Designer":
            return b["id"]
    workspaces = store.workspaces()
    if not workspaces:
        return None
    risk = next((w for w in workspaces if w["name"] == "Risk Ops"), workspaces[0])
    return store.add_bot(
        risk["id"], "Workflow Designer", DESIGNER_PROMPT,
        description="Describe a manual workflow; get back an SOP draft to approve.",
        tools=[], skills=[],
    )


def seed(store, skills_dir):
    if store.workspaces():
        return False

    for fname, name, title in [
        ("signal-review.md", "signal-review", "Signal review SOP"),
        ("ops-report.md", "ops-report", "Operations report SOP"),
    ]:
        store.add_skill(name, title, _read(os.path.join(skills_dir, fname)))

    risk = store.add_workspace("Risk Ops", "Market monitoring and alert review")
    payments = store.add_workspace("Payments Ops",
                                   "A second workspace, isolated from Risk Ops")

    signal_bot = store.add_bot(
        risk, "Signal Review Bot",
        "You are a risk analyst's assistant. You investigate market-data alerts: "
        "pull the evidence, run the deterministic checks, attribute the likely "
        "cause, and draft a report for human review.",
        description="Investigates price alerts end to end and drafts review-ready reports.",
        tools=["alerts_list_open", "alerts_get", "market_quotes", "risk_deviation_check"],
        skills=["signal-review"],
    )
    store.add_bot(
        risk, "Ops Reporter",
        "You produce concise operational status reports for the monitoring stack.",
        description="Summarises alert load and pipeline health.",
        tools=["metrics_summary", "alerts_list_open"],
        skills=["ops-report"],
    )
    store.add_bot(
        payments, "Recon Helper",
        "You help payments-ops staff triage open alerts. You only read; humans act.",
        description="Alert triage helper for the payments workspace.",
        tools=["alerts_list_open"],
        skills=[],
    )

    store.add_routine(
        risk, signal_bot, "Daily signal sweep",
        "Sweep the open alerts, pick the most severe one, review it end to end "
        "and produce a report.",
        1440,
    )
    return True
