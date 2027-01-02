"""Storage. Every read or write of a workspace's data names that workspace."""
import os, sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
SCHEMA = """
CREATE TABLE IF NOT EXISTS workspaces(id INTEGER PRIMARY KEY, name TEXT NOT NULL, sample INTEGER NOT NULL DEFAULT 0,
  key TEXT UNIQUE NOT NULL, ai_calls INTEGER NOT NULL DEFAULT 0, last_seen TEXT, undo TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS people(id INTEGER PRIMARY KEY, ws INTEGER NOT NULL REFERENCES workspaces(id), name TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('crm','sales','engineer','architect','vp','manager')), tower TEXT NOT NULL DEFAULT '',
  chat_id INTEGER, code TEXT UNIQUE, step TEXT, stage_id INTEGER,
  email TEXT UNIQUE, pw TEXT);
CREATE TABLE IF NOT EXISTS stages(id INTEGER PRIMARY KEY, ws INTEGER NOT NULL REFERENCES workspaces(id), tower TEXT NOT NULL,
  name TEXT NOT NULL, amount REAL NOT NULL DEFAULT 0, flats INTEGER NOT NULL DEFAULT 0, plan TEXT NOT NULL, ask_on TEXT NOT NULL,
  locked INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'planned', due TEXT, note TEXT, finished TEXT, cert_no TEXT,
  cert_file TEXT, approved_at TEXT, raised_at TEXT, blocked TEXT, sent_back TEXT, reminded TEXT, alerted TEXT, question TEXT,
  called INTEGER NOT NULL DEFAULT 0, round INTEGER NOT NULL DEFAULT 1);
CREATE UNIQUE INDEX IF NOT EXISTS one_stage ON stages(ws, lower(tower), lower(name));
CREATE TABLE IF NOT EXISTS photos(id INTEGER PRIMARY KEY, stage_id INTEGER NOT NULL REFERENCES stages(id) ON DELETE CASCADE,
  round INTEGER NOT NULL, file_id TEXT, name TEXT);
CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, ws INTEGER NOT NULL, stage_id INTEGER NOT NULL REFERENCES stages(id) ON DELETE CASCADE,
  at TEXT NOT NULL, who TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, ws INTEGER NOT NULL, person_id INTEGER NOT NULL, stage_id INTEGER,
  mine INTEGER NOT NULL, text TEXT NOT NULL, photos INTEGER NOT NULL DEFAULT 0, tg_id INTEGER, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS calls(id INTEGER PRIMARY KEY, ws INTEGER NOT NULL, stage_id INTEGER NOT NULL REFERENCES stages(id) ON DELETE CASCADE,
  at TEXT NOT NULL, who TEXT NOT NULL, words TEXT NOT NULL, summary TEXT NOT NULL, voice INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS delays(id INTEGER PRIMARY KEY, ws INTEGER NOT NULL, stage_id INTEGER NOT NULL REFERENCES stages(id) ON DELETE CASCADE,
  at TEXT NOT NULL, old TEXT NOT NULL, new TEXT, kind TEXT, words TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY, ws INTEGER, sample INTEGER NOT NULL, at TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY, ws INTEGER NOT NULL, stage_id INTEGER, delay_id INTEGER, address TEXT NOT NULL, subject TEXT NOT NULL, data TEXT NOT NULL,
  ref TEXT NOT NULL, at TEXT NOT NULL, due INTEGER NOT NULL, tries INTEGER NOT NULL DEFAULT 0, sent_at TEXT, dead INTEGER NOT NULL DEFAULT 0, error TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, at TEXT NOT NULL, who TEXT NOT NULL, name TEXT NOT NULL, sample INTEGER NOT NULL, props TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS e1 ON events(name, sample);
CREATE INDEX IF NOT EXISTS h1 ON history(stage_id); CREATE INDEX IF NOT EXISTS m1 ON messages(person_id);
CREATE INDEX IF NOT EXISTS p1 ON people(chat_id);
"""

def folder():
    path = Path(os.environ.get("DATA_DIR", "data"))
    (path / "photos").mkdir(parents=True, exist_ok=True)
    return path

@contextmanager
def connect():
    con = sqlite3.connect(folder() / "siteyes.db", timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with con:
            yield con
    finally:
        con.close()

def init():
    with connect() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)
        for table, column in (("stages", "quiet_since"), ("stages", "done_on"), ("stages", "ask_key"), ("people", "phone"), ("people", "tgcode"), ("people", "run"), ("calls", "undo"), ("stages", "draft"), ("stages", "units"), ("stages", "picked"), ("stages", "plan_name"), ("workspaces", "cert"), ("delays", "restart"), ("workspaces", "crm_email"), ("workspaces", "mail_new"), ("workspaces", "mail_code"), ("stages", "sent_to"), ("messages", "who"), ("messages", "seq"), ("history", "seq")):
            if column not in [c["name"] for c in con.execute(f"PRAGMA table_info({table})")]: con.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
        # the full price of the flats, and the share of it that this stage may ask for. amount is the demand
        for column in ("price", "share"):
            if column not in [c["name"] for c in con.execute("PRAGMA table_info(stages)")]: con.execute(f"ALTER TABLE stages ADD COLUMN {column} REAL NOT NULL DEFAULT 0")
        # from the version where the engineer, architect and VP each had a step
        con.execute("UPDATE stages SET status='manager', quiet_since=? WHERE status IN ('engineer','architect','vp')", (stamp(),))
        con.execute("UPDATE people SET role='manager' WHERE role='engineer'")

def rows(sql, *args):
    with connect() as con:
        return [dict(r) for r in con.execute(sql, args)]

def row(sql, *args):
    found = rows(sql, *args)
    return found[0] if found else None

def run(sql, *args):
    """Returns (rows changed, new id)."""
    with connect() as con:
        cur = con.execute(sql, args)
        return cur.rowcount, cur.lastrowid

def now(): return datetime.now(IST)
def stamp(): return now().strftime("%Y-%m-%d %H:%M")
def seq(): return now().isoformat()        # the order of things inside one minute
def today(): return now().date()
def day(n, start=None): return ((date.fromisoformat(start) if start else today()) + timedelta(days=n)).isoformat()
def nice(d):
    """"7 Jan", with the year when it is more than half a year away."""
    if not d: return ""
    x = date.fromisoformat(d[:10])
    return f"{x.day} {x.strftime('%b')}" + (f" {x.year}" if abs((x - today()).days) > 180 else "")
