"""Built-in read-only demo connectors.

Data lives in local CSV/JSON files so a fresh clone runs anywhere. In a real
deployment each function would call an internal API using service credentials
held by the broker process — never by the model.
"""
import csv
import json
import os
import statistics


def register_builtin(broker, data_dir):
    quotes_path = os.path.join(data_dir, "quotes.csv")
    alerts_path = os.path.join(data_dir, "alerts.json")

    def _load_alerts():
        with open(alerts_path, encoding="utf-8") as f:
            return json.load(f)

    def _load_quotes(symbol):
        rows = []
        with open(quotes_path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row["symbol"].upper() == symbol.upper():
                    rows.append({"source": row["source"], "price": float(row["price"])})
        if not rows:
            raise ValueError("no quotes for symbol %s" % symbol)
        return rows

    def market_quotes(symbol):
        return {"symbol": symbol.upper(), "quotes": _load_quotes(symbol)}

    def alerts_list_open():
        return {"alerts": [a for a in _load_alerts() if a.get("status") == "open"]}

    def alerts_get(alert_id):
        for a in _load_alerts():
            if a["id"].upper() == str(alert_id).upper():
                return a
        raise ValueError("no alert %s" % alert_id)

    def risk_deviation_check(symbol, threshold_pct=5.0):
        quotes = _load_quotes(symbol)
        if len(quotes) < 3:
            raise ValueError("need at least 3 sources, got %d" % len(quotes))
        median = statistics.median(q["price"] for q in quotes)
        sources = []
        flagged = []
        for q in quotes:
            dev = (q["price"] - median) * 100.0 / median
            row = {"source": q["source"], "price": q["price"],
                   "deviation_pct": round(dev, 4)}
            sources.append(row)
            if abs(dev) > float(threshold_pct):
                flagged.append(row)
        return {"symbol": symbol.upper(), "median": median,
                "threshold_pct": float(threshold_pct),
                "sources": sources, "flagged": flagged}

    def metrics_summary():
        alerts = _load_alerts()
        open_n = len([a for a in alerts if a.get("status") == "open"])
        return {
            "alerts_open": open_n,
            "alerts_closed_7d": len(alerts) - open_n,
            "pipelines": [
                {"name": "quotes-ingest", "status": "healthy", "lag_s": 3},
                {"name": "alert-engine", "status": "healthy", "lag_s": 1},
                {"name": "ref-data-sync", "status": "degraded", "lag_s": 127},
            ],
        }

    broker.register(
        "alerts_list_open",
        "List the open monitoring alerts.",
        {"type": "object", "properties": {}, "required": []},
        alerts_list_open)
    broker.register(
        "alerts_get",
        "Fetch a single alert by id, e.g. A-101.",
        {"type": "object",
         "properties": {"alert_id": {"type": "string", "description": "Alert id such as A-101"}},
         "required": ["alert_id"]},
        alerts_get)
    broker.register(
        "market_quotes",
        "Latest price quotes for a symbol from every reference source.",
        {"type": "object",
         "properties": {"symbol": {"type": "string", "description": "Instrument symbol, e.g. NEOX"}},
         "required": ["symbol"]},
        market_quotes)
    broker.register(
        "risk_deviation_check",
        "Deterministic median-based deviation check across quote sources; "
        "flags any source outside threshold_pct (default 5%, a demo value).",
        {"type": "object",
         "properties": {
             "symbol": {"type": "string", "description": "Instrument symbol, e.g. NEOX"},
             "threshold_pct": {"type": "number", "description": "Band in percent, default 5.0"}},
         "required": ["symbol"]},
        risk_deviation_check)
    broker.register(
        "metrics_summary",
        "Operational summary of the monitoring stack: alert load and pipeline health.",
        {"type": "object", "properties": {}, "required": []},
        metrics_summary)
