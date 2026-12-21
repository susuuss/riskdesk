#!/usr/bin/env python3
"""Start RiskDesk: seed demo data, start the routine scheduler, serve the UI.

    python run.py            # mock provider, no API key needed
    RISKDESK_PROVIDER=anthropic ANTHROPIC_API_KEY=... python run.py
"""
import os

import uvicorn

from riskdesk.app import create_app
from riskdesk.broker import ToolBroker
from riskdesk.scheduler import RoutineScheduler
from riskdesk.seed import ensure_designer, seed
from riskdesk.store import Store
from riskdesk.tools_builtin import register_builtin

BASE = os.path.dirname(os.path.abspath(__file__))

store = Store(os.environ.get("RISKDESK_DB", os.path.join(BASE, "riskdesk.db")))
broker = ToolBroker(store)
register_builtin(broker, os.path.join(BASE, "data"))
seed(store, os.path.join(BASE, "skills"))
ensure_designer(store)
scheduler = RoutineScheduler(store, broker)
app = create_app(store, broker, scheduler)

if __name__ == "__main__":
    scheduler.start()
    port = int(os.environ.get("RISKDESK_PORT", "8787"))
    print("RiskDesk running at http://127.0.0.1:%d" % port)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
