"""Background routine runner — a tiny cron for scheduled bot runs."""
import threading
import time
import traceback

from .agent import run_agent


class RoutineScheduler:
    def __init__(self, store, broker, poll_seconds=15):
        self.store = store
        self.broker = broker
        self.poll_seconds = poll_seconds
        self._thread = None

    def start(self):
        if self._thread:
            return
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name="riskdesk-routines")
        self._thread.start()

    def _loop(self):
        while True:
            try:
                self.tick()
            except Exception:
                traceback.print_exc()
            time.sleep(self.poll_seconds)

    def tick(self, now=None):
        for routine in self.store.due_routines(now or time.time()):
            self.run_routine(routine)

    def run_routine(self, routine):
        """Run one routine now; save the report as an artifact."""
        bot = self.store.bot(routine["bot_id"])
        started = time.time()
        if not bot:
            status = "error: bot missing"
        else:
            try:
                events = run_agent(self.store, self.broker, routine["workspace_id"],
                                   bot, "routine:%s" % routine["name"],
                                   routine["prompt"])
                final = ""
                for e in events:
                    if e["type"] == "final":
                        final = e["content"]
                title = "%s — %s" % (routine["name"],
                                     time.strftime("%Y-%m-%d %H:%M",
                                                   time.localtime(started)))
                self.store.add_artifact(routine["workspace_id"], title, final,
                                        bot["name"], "routine")
                status = "ok"
            except Exception as exc:
                status = "error: %s" % exc
        self.store.update_routine_run(routine["id"], started,
                                      started + routine["interval_minutes"] * 60,
                                      status)
        return status
