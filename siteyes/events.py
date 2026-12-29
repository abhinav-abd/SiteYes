"""Analytics. Each event is kept in our own table and, if POSTHOG_KEY is set, sent to PostHog.
Never put names, notes, photos or amounts in an event: only what happened, and whether it was a sample."""
import hashlib, json, os, queue, threading
import requests
from . import db

STEPS = (("Signed up", "workspace_created"), ("Onboarded: started a stage", "stage_started"), ("Engineer replied", "engineer_replied"), ("Certificate added", "certificate_added"),
         ("VP approved", "vp_approved"), ("Reached ready for demand", "demand_ready"), ("Raised a demand", "demand_raised"), ("Came back another day", "returned"))
AFTER = {"ask": ("stage_started",), "certify": ("certificate_added",), "approve": ("vp_approved", "demand_ready"), "raise": ("demand_raised",)}
SAFE = {"action", "by", "why"}
line, worker = queue.Queue(maxsize=1000), None

def track(ws, name, **props):
    """Never lets analytics break the product."""
    try:
        w = db.row("SELECT key, sample FROM workspaces WHERE id=?", ws)
        who = hashlib.sha256(w["key"].encode()).hexdigest()[:20]        # cannot be turned back into a project
        props = {k: v for k, v in props.items() if k in SAFE}
        db.run("INSERT INTO events(at,who,name,sample,props) VALUES(?,?,?,?,?)", db.stamp(), who, name, w["sample"], json.dumps(props))
        if os.environ.get("POSTHOG_KEY"):
            start()
            line.put_nowait({"event": name, "distinct_id": who, "timestamp": db.now().isoformat(), "properties": {**props, "sample": bool(w["sample"]), "$process_person_profile": False}})
    except Exception as e:
        print("Event lost:", type(e).__name__, flush=True)

def start():
    global worker
    if worker is None or not worker.is_alive():
        worker = threading.Thread(target=deliver, daemon=True)
        worker.start()

def deliver():
    while True:
        event = line.get()
        try: post({"api_key": os.environ.get("POSTHOG_KEY"), **event})
        except requests.RequestException as e: print("PostHog unreachable:", type(e).__name__, flush=True)
        line.task_done()

def post(body): requests.post(os.environ.get("POSTHOG_HOST", "https://us.i.posthog.com").rstrip("/") + "/i/v0/e/", json=body, timeout=10).raise_for_status()

def seen(w):
    """Counts a visit on a later day once."""
    day = db.today().isoformat()
    if w["last_seen"] == day: return
    changed, _ = db.run("UPDATE workspaces SET last_seen=? WHERE id=? AND COALESCE(last_seen,'')<>?", day, w["id"], day)
    if changed and w["last_seen"]: track(w["id"], "returned")

def funnel(sample):
    """[(step, projects that reached it)]"""
    return [(label, db.row("SELECT COUNT(DISTINCT who) n FROM events WHERE name=? AND sample=?", name, int(sample))["n"]) for label, name in STEPS]

def agent():
    """How often the agent's choice was used, against fixed rules, and how often it failed."""
    n = lambda where: db.row("SELECT COUNT(*) n FROM events WHERE " + where)["n"]
    return {"Chosen by the AI": n("name='agent_action' AND props LIKE '%\"by\": \"ai\"%'"), "Chosen by fixed rules": n("name='agent_action' AND props LIKE '%\"by\": \"rules\"%'"), "AI failed or was refused": n("name='agent_failed'")}
