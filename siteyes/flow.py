"""The steps of a stage: planned, engineer, architect, vp, crm, raised.
Every change goes through act(), which checks who is asking and which step the stage is on."""
import secrets
from datetime import date
from . import db, events

PHOTOS_NEEDED = 4
DAYS = {"engineer": 2, "architect": 1, "vp": 1, "crm": 1}   # time each person gets
ASK_BEFORE = 3                                              # days before the planned date
WAITING = tuple(DAYS)

class Refused(Exception):
    """The action is not allowed. The message is safe to show."""

# action: (who may do it, steps it is allowed on)
RULES = {
    "ask":       (("crm", "siteyes"), ("planned", "draft", "blocked")),
    "remind_me": (("siteyes",), ("planned",)),
    "plan":      (("crm",), ("planned", "draft")),
    "lock":      (("crm",), ("planned", "draft")),
    "finish":    (("engineer", "siteyes"), ("engineer",)),
    "delay":     (("engineer", "siteyes"), ("engineer",)),
    "block":     (("engineer", "siteyes"), ("engineer",)),
    "certify":   (("architect",), ("architect",)),
    "approve":   (("vp",), ("vp",)),
    "send_back": (("architect", "vp"), ("architect", "vp")),
    "raise":     (("crm",), ("crm",)),
    "unraise":   (("crm",), ("raised",)),
}

def new_workspace(name, sample=False):
    _, ws = db.run("INSERT INTO workspaces(name,sample,key,created_at) VALUES(?,?,?,?)", name, int(sample), secrets.token_urlsafe(16), db.stamp())
    events.track(ws, "workspace_created")
    return ws

def add_person(ws, name, role, tower=""):
    _, pid = db.run("INSERT INTO people(ws,name,role,tower,code) VALUES(?,?,?,?,?)", ws, name.strip(), role, tower.strip(), secrets.token_urlsafe(12))
    return pid

def add_stage(ws, tower, name, plan, amount=0, flats=0, locked=False):
    date.fromisoformat(plan)
    ask_on = db.day(-ASK_BEFORE, plan)
    status = "draft" if ask_on <= db.today().isoformat() and not locked else "planned"
    _, sid = db.run("INSERT INTO stages(ws,tower,name,plan,ask_on,amount,flats,locked,status) VALUES(?,?,?,?,?,?,?,?,?)",
                    ws, tower.strip(), name.strip(), plan, ask_on, amount, flats, int(locked), status)
    log(ws, sid, "CRM team", "added", f"Planned for {db.nice(plan)}")
    return sid

def stage(ws, sid):
    found = db.row("SELECT * FROM stages WHERE id=? AND ws=?", sid, ws)
    if not found:
        raise Refused("That stage was not found.")
    return found

def title(s): return f"{'' if s['tower'].lower().startswith(('tower', 'block', 'wing')) else 'Tower '}{s['tower']}, {s['name']}"

def people(ws, role, tower=None):
    found = db.rows("SELECT * FROM people WHERE ws=? AND role=? ORDER BY id", ws, role)
    if tower is not None:
        found = [p for p in found if p["tower"].lower() == tower.lower()] or [p for p in found if not p["tower"]]
    return found

def delete_workspace(ws):
    """Everything in it, files included."""
    files = [x["name"] for x in db.rows("SELECT p.name FROM photos p JOIN stages s ON s.id=p.stage_id WHERE s.ws=? AND p.name IS NOT NULL", ws)]
    files += [x["cert_file"].split(":")[2] for x in db.rows("SELECT cert_file FROM stages WHERE ws=? AND cert_file LIKE '%:%:%'", ws)]
    for t in ("messages", "history", "stages", "people"): db.run(f"DELETE FROM {t} WHERE ws=?", ws)
    db.run("DELETE FROM workspaces WHERE id=?", ws)
    for name in files: (db.folder() / "photos" / name).unlink(missing_ok=True)

def drop_old_samples(days=14):
    """Sample projects are thrown away after two weeks."""
    for w in db.rows("SELECT id FROM workspaces WHERE sample=1 AND created_at<?", db.day(-days)): delete_workspace(w["id"])

def photos(s): return db.rows("SELECT * FROM photos WHERE stage_id=? AND round=? ORDER BY id", s["id"], s["round"])

def log(ws, sid, who, action, detail=""):
    db.run("INSERT INTO history(ws,stage_id,at,who,action,detail) VALUES(?,?,?,?,?,?)", ws, sid, db.stamp(), who, action, detail[:300])

def past(d, label="date"):
    try:
        found = date.fromisoformat(d or "")
    except (TypeError, ValueError):
        raise Refused(f"Give the {label} as a real date.")
    return found

def act(ws, sid, role, action, who=None, **data):
    """Do one action. role is 'siteyes' for the agent and the clock. Returns the stage after the change."""
    if action not in RULES:
        raise Refused("SiteYes cannot do that.")
    roles, steps = RULES[action]
    if role not in roles:
        raise Refused("Only the " + " or ".join({"crm": "CRM team", "vp": "VP"}.get(r, r) for r in roles if r != "siteyes") + " can do that.")
    s = stage(ws, sid)
    if s["status"] not in steps:
        raise Refused("This stage has already moved on.")
    if action in ("certify", "approve") and role != s["status"]:
        raise Refused("It is not your turn on this stage.")
    if action == "send_back" and role != s["status"]:
        raise Refused("It is not your turn on this stage.")
    new, detail = {}, ""

    if action == "ask":
        new = {"status": "engineer", "due": db.day(DAYS["engineer"]), "blocked": None, "question": None, "note": None}
        detail = f"Reply by {db.nice(new['due'])}"
    elif action == "remind_me":
        new = {"status": "draft"}
    elif action == "plan":
        plan = past(data.get("plan"), "planned date").isoformat()
        ask_on = db.day(-ASK_BEFORE, plan)
        new = {"plan": plan, "ask_on": ask_on, "status": "draft" if ask_on <= db.today().isoformat() and not s["locked"] else "planned"}
        detail = db.nice(plan)
    elif action == "lock":
        new = {"locked": int(bool(data.get("locked"))), "status": "planned"}
        detail = "Date fixed" if new["locked"] else "Date not fixed"
    elif action == "finish":
        finished = past(data.get("finished"), "finish date")
        if finished > db.today():
            raise Refused("The finish date cannot be in the future.")
        if len(photos(s)) < PHOTOS_NEEDED:
            raise Refused(f"{PHOTOS_NEEDED} photos are needed.")
        new = {"status": "architect", "due": db.day(DAYS["architect"]), "finished": finished.isoformat(), "sent_back": None, "question": None}
        detail = f"Finished {db.nice(new['finished'])}"
    elif action == "delay":
        plan = past(data.get("plan"), "new date")
        if not db.today() <= plan <= date.fromisoformat(db.day(400)):
            raise Refused("The new date must be from today onwards.")
        # the engineer named this day, so ask on it and not before
        new = {"status": "planned", "plan": plan.isoformat(), "ask_on": plan.isoformat(), "locked": 1, "due": None, "question": None, "note": None, "round": s["round"] + 1}
        detail = f"New date {db.nice(new['plan'])}"
    elif action == "block":
        why = (data.get("why") or "").strip()[:200]
        if not why:
            raise Refused("Say what is stopping the work.")
        new = {"status": "blocked", "blocked": why, "due": None, "question": None}
        detail = why
    elif action == "certify":
        number = (data.get("number") or "").strip()[:60]
        if not number:
            raise Refused("The certificate number is needed.")
        if not data.get("file"):
            raise Refused("The signed certificate is needed.")
        new = {"status": "vp", "due": db.day(DAYS["vp"]), "cert_no": number, "cert_file": data["file"]}
        detail = number
    elif action == "approve":
        new = {"status": "crm", "due": db.day(DAYS["crm"]), "approved_at": db.stamp()}
    elif action == "send_back":
        why = (data.get("why") or "").strip()[:200]
        if not why:
            raise Refused("Give a reason.")
        new = {"status": "engineer", "due": db.day(DAYS["engineer"]), "sent_back": why, "finished": None, "cert_no": None,
               "cert_file": None, "note": None, "round": s["round"] + 1}
        detail = why
    elif action == "raise":
        new = {"status": "raised", "due": None, "raised_at": db.stamp()}
    elif action == "unraise":
        new = {"status": "crm", "due": db.day(DAYS["crm"]), "raised_at": None}

    new.update(reminded=None, alerted=None)
    # the WHERE makes a second tap, or two people at once, change nothing
    changed, _ = db.run(f"UPDATE stages SET {','.join(k + '=?' for k in new)} WHERE id=? AND ws=? AND status=? AND round=?",
                        *new.values(), sid, ws, s["status"], s["round"])
    if not changed:
        raise Refused("This stage has already moved on.")
    log(ws, sid, who or {"siteyes": "SiteYes", "crm": "CRM team", "vp": "VP"}.get(role, role.title()), action, detail)
    for name in events.AFTER.get(action, ()): events.track(ws, name)
    return stage(ws, sid)
