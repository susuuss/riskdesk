"""SQLite persistence. Plain stdlib: one short-lived connection per call."""
import json
import sqlite3
import time
import uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS workspaces (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  description TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS bots (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL,
  name TEXT NOT NULL,
  description TEXT DEFAULT '',
  system_prompt TEXT NOT NULL,
  tools TEXT NOT NULL DEFAULT '[]',
  skills TEXT NOT NULL DEFAULT '[]',
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS skills (
  name TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS routines (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL,
  bot_id TEXT NOT NULL,
  name TEXT NOT NULL,
  prompt TEXT NOT NULL,
  interval_minutes INTEGER NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  next_run REAL,
  last_run REAL,
  last_status TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS artifacts (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL,
  title TEXT NOT NULL,
  content TEXT NOT NULL,
  created_by TEXT NOT NULL,
  source TEXT NOT NULL,
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  workspace_id TEXT NOT NULL,
  user TEXT NOT NULL,
  bot TEXT NOT NULL,
  tool TEXT NOT NULL,
  args TEXT NOT NULL,
  ok INTEGER NOT NULL,
  detail TEXT DEFAULT ''
);
"""


def _new_id(prefix):
    return "%s_%s" % (prefix, uuid.uuid4().hex[:10])


class Store:
    def __init__(self, path):
        self.path = path
        conn = self._conn()
        try:
            conn.executescript(SCHEMA)
            conn.commit()
        finally:
            conn.close()

    def _conn(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def _all(self, sql, args=()):
        conn = self._conn()
        try:
            return [dict(r) for r in conn.execute(sql, args).fetchall()]
        finally:
            conn.close()

    def _one(self, sql, args=()):
        rows = self._all(sql, args)
        return rows[0] if rows else None

    def _exec(self, sql, args=()):
        conn = self._conn()
        try:
            conn.execute(sql, args)
            conn.commit()
        finally:
            conn.close()

    # --- workspaces ---

    def add_workspace(self, name, description=""):
        wid = _new_id("ws")
        self._exec("INSERT INTO workspaces (id,name,description) VALUES (?,?,?)",
                   (wid, name, description))
        return wid

    def workspaces(self):
        return self._all("SELECT * FROM workspaces ORDER BY name")

    # --- bots ---

    @staticmethod
    def _decode_bot(row):
        if not row:
            return None
        row["tools"] = json.loads(row["tools"])
        row["skills"] = json.loads(row["skills"])
        return row

    def add_bot(self, workspace_id, name, system_prompt, description="", tools=None, skills=None):
        bid = _new_id("bot")
        self._exec(
            "INSERT INTO bots (id,workspace_id,name,description,system_prompt,tools,skills,created_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (bid, workspace_id, name, description, system_prompt,
             json.dumps(tools or []), json.dumps(skills or []), time.time()))
        return bid

    def bots(self, workspace_id=None):
        if workspace_id:
            rows = self._all("SELECT * FROM bots WHERE workspace_id=? ORDER BY created_at",
                             (workspace_id,))
        else:
            rows = self._all("SELECT * FROM bots ORDER BY created_at")
        return [self._decode_bot(r) for r in rows]

    def bot(self, bot_id):
        return self._decode_bot(self._one("SELECT * FROM bots WHERE id=?", (bot_id,)))

    # --- skills ---

    def add_skill(self, name, title, content):
        self._exec("INSERT OR REPLACE INTO skills (name,title,content) VALUES (?,?,?)",
                   (name, title, content))

    def skills(self):
        return self._all("SELECT * FROM skills ORDER BY name")

    def skill(self, name):
        return self._one("SELECT * FROM skills WHERE name=?", (name,))

    # --- routines ---

    def add_routine(self, workspace_id, bot_id, name, prompt, interval_minutes, next_run=None):
        rid = _new_id("rt")
        self._exec(
            "INSERT INTO routines (id,workspace_id,bot_id,name,prompt,interval_minutes,enabled,next_run)"
            " VALUES (?,?,?,?,?,?,1,?)",
            (rid, workspace_id, bot_id, name, prompt, interval_minutes,
             next_run if next_run is not None else time.time()))
        return rid

    def routines(self, workspace_id=None):
        if workspace_id:
            return self._all("SELECT * FROM routines WHERE workspace_id=? ORDER BY name",
                             (workspace_id,))
        return self._all("SELECT * FROM routines ORDER BY name")

    def routine(self, rid):
        return self._one("SELECT * FROM routines WHERE id=?", (rid,))

    def due_routines(self, now):
        return self._all(
            "SELECT * FROM routines WHERE enabled=1 AND next_run IS NOT NULL AND next_run<=?",
            (now,))

    def update_routine_run(self, rid, last_run, next_run, status):
        self._exec("UPDATE routines SET last_run=?, next_run=?, last_status=? WHERE id=?",
                   (last_run, next_run, status, rid))

    # --- artifacts ---

    def add_artifact(self, workspace_id, title, content, created_by, source):
        aid = _new_id("art")
        self._exec(
            "INSERT INTO artifacts (id,workspace_id,title,content,created_by,source,created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (aid, workspace_id, title, content, created_by, source, time.time()))
        return aid

    def artifacts(self, workspace_id):
        return self._all(
            "SELECT id,workspace_id,title,created_by,source,created_at FROM artifacts"
            " WHERE workspace_id=? ORDER BY created_at DESC", (workspace_id,))

    def artifact(self, aid):
        return self._one("SELECT * FROM artifacts WHERE id=?", (aid,))

    # --- audit ---

    def add_audit(self, workspace_id, user, bot, tool, args, ok, detail=""):
        self._exec(
            "INSERT INTO audit (ts,workspace_id,user,bot,tool,args,ok,detail)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (time.time(), workspace_id, user, bot, tool, args, 1 if ok else 0, detail))

    def audit(self, workspace_id, limit=200):
        return self._all("SELECT * FROM audit WHERE workspace_id=? ORDER BY id DESC LIMIT ?",
                         (workspace_id, limit))
