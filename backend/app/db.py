"""SQLite repository. Every case-scoped read takes `owner`; a wrong owner behaves like 'not found'."""
import json, sqlite3, threading, uuid
from datetime import datetime, timezone
from pathlib import Path
from .states import check_transition

SCHEMA = """
CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY, owner TEXT NOT NULL, goal TEXT, service_id TEXT,
  nationality TEXT, language TEXT, state TEXT, internal_status TEXT, government_status TEXT,
  visa_expiry_date TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS tasks(case_id TEXT, id TEXT, title TEXT, depends_on TEXT, status TEXT,
  updated_at TEXT, PRIMARY KEY(case_id,id));
CREATE TABLE IF NOT EXISTS documents(case_id TEXT, id TEXT, type TEXT, file TEXT, extracted INTEGER DEFAULT 0,
  fields_raw TEXT, boxes TEXT, mode TEXT, blocked TEXT, synthetic INTEGER DEFAULT 1, created_at TEXT,
  PRIMARY KEY(case_id,id));
CREATE TABLE IF NOT EXISTS requirements(case_id TEXT, id TEXT, status TEXT, assessed_status TEXT, detail TEXT,
  updated_at TEXT, PRIMARY KEY(case_id,id));
CREATE TABLE IF NOT EXISTS approvals(id TEXT PRIMARY KEY, case_id TEXT, tool TEXT, payload_hash TEXT, payload TEXT,
  approved_by TEXT, status TEXT, created_at TEXT, decided_at TEXT);
CREATE TABLE IF NOT EXISTS drafts(id TEXT PRIMARY KEY, case_id TEXT, channel TEXT, recipient TEXT, subject TEXT,
  body TEXT, send_enabled INTEGER, reason TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, run_id TEXT, event_id TEXT,
  ts TEXT, type TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS checkpoints(seq INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, run_id TEXT, step INTEGER,
  data TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS model_context_log(seq INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, run_id TEXT,
  step INTEGER, kind TEXT, content TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY, case_id TEXT, news_id TEXT, text TEXT, created_at TEXT,
  UNIQUE(case_id,news_id));
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, case_id TEXT, mode TEXT, model_id TEXT, status TEXT,
  reason TEXT, started_at TEXT, ended_at TEXT, tool_calls INTEGER DEFAULT 0, distinct_tools TEXT, executor TEXT DEFAULT 'local');
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class Repo:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.db.executescript(SCHEMA)
            try:
                self.db.execute("ALTER TABLE runs ADD COLUMN executor TEXT DEFAULT 'local'")
            except sqlite3.OperationalError:
                pass

    # -- helpers
    def _q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def _x(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args)

    # -- cases
    def create_case(self, owner, goal, service_id, nationality, language, visa_expiry_date, tasks) -> dict:
        with self.lock:
            n = self._q("SELECT COUNT(*) c FROM cases")[0]["c"]
            cid = f"demo-{n + 1:03d}"
            while self._q("SELECT 1 FROM cases WHERE id=?", (cid,)):
                n += 1
                cid = f"demo-{n + 1:03d}"
            t = now()
            self._x("INSERT INTO cases VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (cid, owner, goal, service_id, nationality, language, "CREATED", "CREATED",
                     "NOT_SUBMITTED", visa_expiry_date, t, t))
            for tk in tasks:
                self._x("INSERT INTO tasks VALUES(?,?,?,?,?,?)",
                        (cid, tk["id"], tk["title"], json.dumps(tk["depends_on"]), "pending", t))
            return self.get_case(cid, owner)

    def get_case(self, case_id, owner):
        r = self._q("SELECT * FROM cases WHERE id=? AND owner=?", (case_id, owner))
        return r[0] if r else None

    def list_cases(self, owner):
        return self._q("SELECT * FROM cases WHERE owner=? ORDER BY created_at", (owner,))

    def set_state(self, case_id, new_state):
        with self.lock:
            old = self._q("SELECT state FROM cases WHERE id=?", (case_id,))[0]["state"]
            check_transition(old, new_state)
            gov = "SUBMITTED_SIMULATED" if new_state == "SUBMITTED_SIMULATED" else None
            self._x("UPDATE cases SET state=?, internal_status=?, updated_at=? WHERE id=?",
                    (new_state, new_state, now(), case_id))
            if gov:
                self._x("UPDATE cases SET government_status=? WHERE id=?", (gov, case_id))
            return old

    # -- tasks
    def tasks(self, case_id):
        rows = self._q("SELECT * FROM tasks WHERE case_id=? ORDER BY id", (case_id,))
        for r in rows:
            r["depends_on"] = json.loads(r["depends_on"])
        return rows

    def set_task(self, case_id, task_id, status):
        self._x("UPDATE tasks SET status=?, updated_at=? WHERE case_id=? AND id=?",
                (status, now(), case_id, task_id))

    def readiness(self, case_id):
        t = self.tasks(case_id)
        done = sum(1 for x in t if x["status"] == "done")
        return {"done": done, "total": len(t)}

    # -- documents
    def add_document(self, case_id, doc_id, type_, file, synthetic=True):
        with self.lock:
            if self._q("SELECT 1 FROM documents WHERE case_id=? AND id=?", (case_id, doc_id)):
                return False
            self._x("INSERT INTO documents(case_id,id,type,file,synthetic,created_at,blocked) VALUES(?,?,?,?,?,?,?)",
                    (case_id, doc_id, type_, file, int(synthetic), now(), "[]"))
            return True

    def documents(self, case_id):
        rows = self._q("SELECT * FROM documents WHERE case_id=? ORDER BY created_at, id", (case_id,))
        for r in rows:
            r["fields_raw"] = json.loads(r["fields_raw"]) if r["fields_raw"] else None
            r["boxes"] = json.loads(r["boxes"]) if r["boxes"] else {}
            r["blocked"] = json.loads(r["blocked"] or "[]")
        return rows

    def document(self, case_id, doc_id):
        return next((d for d in self.documents(case_id) if d["id"] == doc_id), None)

    def save_extraction(self, case_id, doc_id, fields, boxes, mode, blocked):
        self._x("UPDATE documents SET extracted=1, fields_raw=?, boxes=?, mode=?, blocked=? WHERE case_id=? AND id=?",
                (json.dumps(fields), json.dumps(boxes), mode, json.dumps(blocked), case_id, doc_id))

    # -- requirements
    def requirements(self, case_id):
        rows = self._q("SELECT * FROM requirements WHERE case_id=? ORDER BY id", (case_id,))
        for r in rows:
            r["detail"] = json.loads(r["detail"] or "{}")
        return rows

    def save_requirement(self, case_id, rid, status, detail):
        with self.lock:
            cur = self._q("SELECT * FROM requirements WHERE case_id=? AND id=?", (case_id, rid))
            if cur:
                changed = cur[0]["status"] != status
                self._x("UPDATE requirements SET status=?, detail=?, updated_at=? WHERE case_id=? AND id=?",
                        (status, json.dumps(detail), now() if changed else cur[0]["updated_at"], case_id, rid))
            else:
                self._x("INSERT INTO requirements VALUES(?,?,?,?,?,?)",
                        (case_id, rid, status, None, json.dumps(detail), now()))

    def mark_assessed(self, case_id, rid):
        self._x("UPDATE requirements SET assessed_status=status WHERE case_id=? AND id=?", (case_id, rid))

    # -- approvals
    def add_approval(self, case_id, tool, payload_hash, payload):
        aid = "apr-" + uuid.uuid4().hex[:8]
        self._x("INSERT INTO approvals VALUES(?,?,?,?,?,?,?,?,?)",
                (aid, case_id, tool, payload_hash, json.dumps(payload), None, "pending", now(), None))
        return aid

    def approvals(self, case_id):
        rows = self._q("SELECT * FROM approvals WHERE case_id=? ORDER BY created_at", (case_id,))
        for r in rows:
            r["payload"] = json.loads(r["payload"])
        return rows

    def decide_approval(self, aid, status, by):
        self._x("UPDATE approvals SET status=?, approved_by=?, decided_at=? WHERE id=? AND status='pending'",
                (status, by, now(), aid))

    # -- drafts
    def add_draft(self, case_id, d):
        did = "drf-" + uuid.uuid4().hex[:8]
        self._x("INSERT INTO drafts VALUES(?,?,?,?,?,?,?,?,?)",
                (did, case_id, d["channel"], d["recipient"], d["subject"], d["body"],
                 int(d["send_enabled"]), d["reason"], now()))
        return did

    def drafts(self, case_id):
        rows = self._q("SELECT * FROM drafts WHERE case_id=? ORDER BY created_at", (case_id,))
        for r in rows:
            r["send_enabled"] = bool(r["send_enabled"])
        return rows

    # -- events / checkpoints / context log
    def add_event(self, case_id, run_id, type_, payload):
        eid = "evt-" + uuid.uuid4().hex[:10]
        ts = now()
        cur = self._x("INSERT INTO events(case_id,run_id,event_id,ts,type,payload) VALUES(?,?,?,?,?,?)",
                      (case_id, run_id, eid, ts, type_, json.dumps(payload)))
        return {"seq": cur.lastrowid, "case_id": case_id, "run_id": run_id, "event_id": eid, "ts": ts,
                "type": type_, "payload": payload}

    def events(self, case_id, after_seq=0):
        rows = self._q("SELECT * FROM events WHERE case_id=? AND seq>? ORDER BY seq", (case_id, after_seq))
        for r in rows:
            r["payload"] = json.loads(r["payload"])
        return rows

    def add_checkpoint(self, case_id, run_id, step, data):
        self._x("INSERT INTO checkpoints(case_id,run_id,step,data,ts) VALUES(?,?,?,?,?)",
                (case_id, run_id, step, json.dumps(data), now()))

    def checkpoints(self, case_id):
        return self._q("SELECT * FROM checkpoints WHERE case_id=? ORDER BY seq", (case_id,))

    def log_context(self, case_id, run_id, step, kind, content):
        self._x("INSERT INTO model_context_log(case_id,run_id,step,kind,content,ts) VALUES(?,?,?,?,?,?)",
                (case_id, run_id, step, kind, content, now()))

    def context_log(self, case_id):
        return self._q("SELECT * FROM model_context_log WHERE case_id=? ORDER BY seq", (case_id,))

    # -- runs
    def start_run(self, run_id, case_id, mode, model_id):
        self._x("INSERT INTO runs(id,case_id,mode,model_id,status,started_at,distinct_tools) VALUES(?,?,?,?,?,?,?)",
                (run_id, case_id, mode, model_id, "running", now(), "[]"))

    def end_run(self, run_id, status, reason, tool_calls, distinct):
        self._x("UPDATE runs SET status=?, reason=?, ended_at=?, tool_calls=?, distinct_tools=? WHERE id=?",
                (status, reason, now(), tool_calls, json.dumps(sorted(distinct)), run_id))

    def runs(self, case_id):
        rows = self._q("SELECT * FROM runs WHERE case_id=? ORDER BY started_at", (case_id,))
        for r in rows:
            r["distinct_tools"] = json.loads(r["distinct_tools"] or "[]")
        return rows

    # -- notifications (P1)
    def add_notification(self, case_id, news_id, text):
        with self.lock:
            try:
                self._x("INSERT INTO notifications VALUES(?,?,?,?,?)",
                        ("ntf-" + uuid.uuid4().hex[:8], case_id, news_id, text, now()))
                return True
            except sqlite3.IntegrityError:
                return False

    def notifications(self, case_id):
        return self._q("SELECT * FROM notifications WHERE case_id=?", (case_id,))
