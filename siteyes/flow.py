"""The steps of a stage: planned, manager (waiting for the project manager), crm (ready for demand), raised.
The project manager is the only contact on site. How he gets the photos and certificate is up to him.
Every change goes through act(), which checks who is asking and which step the stage is on."""
import re, secrets, time
from datetime import date
from . import db, events

PHOTOS_NEEDED = 4
DAYS = {"manager": 1, "crm": 1}                             # time each person gets
QUIET_HOURS = 24                                            # no reply for this long: tell the CRM team to call
ASK_BEFORE = 3                                              # days before the planned date
WAITING = tuple(DAYS)

CAUSES = {"material": r"material|steel|cement|sand|concrete|rmc|brick(?!work)|saman|maal|सीमेंट|स्टील|मटेरियल|मटीरियल|रेत|कंक्रीट|सामान|माल", "labour": r"labou?r|worker|manpower|kamgar|mazdoor|contractor|लेबर|मजदूर|मज़दूर|कामगार|ठेकेदार",
          "drawings": r"drawing|design|consultant|structural|modification|revis|ड्रॉइंग|ड्राइंग|डिज़ाइन|डिजाइन"}      # why a stage is late, for the monthly count

def cause(text):
    """Every cause the words mention, like "material,labour", or None."""
    return ",".join(k for k, words in CAUSES.items() if re.search(words, text or "", re.I)) or None

def causes(kind):
    """"material,labour" as "Material, Labour"."""
    return ", ".join(k.title() for k in (kind or "").split(",") if k)

PICTURES = re.compile(r"\b(photos?|pics?|pictures?|images?|blur\w*|clear|dhund\w*)\b|फोटो", re.I)

class Refused(Exception):
    """The action is not allowed. The message is safe to show."""

# action: (who may do it, steps it is allowed on)
RULES = {
    "ask":       (("crm", "siteyes"), ("planned", "draft", "blocked")),
    "early":     (("siteyes",), ("planned", "draft", "blocked")),
    "remind_me": (("siteyes",), ("planned",)),
    "plan":      (("crm",), ("planned", "draft")),
    "lock":      (("crm",), ("planned", "draft")),
    "finish":    (("siteyes",), ("manager",)),
    "delay":     (("siteyes",), ("planned", "draft", "manager", "blocked")),
    "block":     (("siteyes",), ("planned", "draft", "manager", "blocked")),
    "send_back": (("crm",), ("crm",)),
    "take_back": (("siteyes",), ("crm",)),
    "raise":     (("crm",), ("crm",)),
    "unraise":   (("crm",), ("raised",)),
}

def new_workspace(name, sample=False):
    _, ws = db.run("INSERT INTO workspaces(name,sample,key,created_at) VALUES(?,?,?,?)", name, int(sample), secrets.token_urlsafe(16), db.stamp())
    events.track(ws, "workspace_created")
    return ws

def add_person(ws, name, role, tower="", phone=""):
    _, pid = db.run("INSERT INTO people(ws,name,role,tower,phone,code) VALUES(?,?,?,?,?,?)", ws, name.strip(), role, tower.strip(), phone.strip(), secrets.token_urlsafe(12))
    if role == "manager":       # he was removed and is added again, so what he wrote before is his
        db.run("UPDATE messages SET person_id=? WHERE ws=? AND lower(who)=lower(?) AND person_id<0", pid, ws, name.strip())
    return pid

def remove_person(p):
    """What a project manager answered stays in the history of his stages, under his name. His phone number, chat and login go."""
    if p["role"] == "manager": db.run("UPDATE messages SET who=?, person_id=-person_id WHERE person_id=?", p["name"], p["id"])        # the number may be given to the next person
    else: db.run("DELETE FROM messages WHERE person_id=?", p["id"])
    db.run("DELETE FROM people WHERE id=?", p["id"])

def add_stage(ws, tower, name, plan, amount=0, flats=0, locked=False, price=0, share=0, units=()):
    """amount is what this stage asks buyers for. With price (all its flats together) and share (its % in the payment plan), it is worked out."""
    if price and share: amount = demand(price, share)
    if units: flats = len(units)
    date.fromisoformat(plan)
    ask_on = db.day(-ASK_BEFORE, plan)
    status = "draft" if ask_on <= db.today().isoformat() and not locked else "planned"
    _, sid = db.run("INSERT INTO stages(ws,tower,name,plan,ask_on,amount,flats,locked,status,price,share,units) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    ws, tower.strip(), name.strip(), plan, ask_on, amount, flats, int(locked), status, price if share else 0, share if price else 0, ",".join(units) or None)
    log(ws, sid, "CRM team", "added", f"Planned for {db.nice(plan)}")
    return sid

def split(s, done):
    """Keep the finished flats on this stage and move the others to a new one. Returns the new stage, or None if all are finished."""
    units = [u for u in (s["units"] or "").split(",") if u]
    done, rest = [u for u in units if u in done], [u for u in units if u not in done]
    if not done or not rest: return None
    base, part = s["plan_name"] or s["name"], lambda some: (s["price"] * len(some) / len(units), s["amount"] * len(some) / len(units))
    name = lambda some: f"{base}, flat{'s' if len(some) > 1 else ''} {', '.join(some)}"
    (price, amount), (price2, amount2), later = part(done), part(rest), db.day(7)
    db.run("UPDATE stages SET name=?, plan_name=?, units=?, flats=?, price=?, amount=? WHERE id=?", name(done), base, ",".join(done), len(done), round(price, 6), round(amount, 6), s["id"])
    _, sid = db.run("INSERT INTO stages(ws,tower,name,plan_name,plan,ask_on,amount,flats,locked,status,price,share,units) VALUES(?,?,?,?,?,?,?,?,1,'planned',?,?,?)",
                    s["ws"], s["tower"], name(rest), base, later, later, round(amount2, 6), len(rest), round(price2, 6), s["share"], ",".join(rest))
    log(s["ws"], s["id"], "SiteYes", "split", f"Finished: {', '.join(done)}. Still to finish: {', '.join(rest)}")
    log(s["ws"], sid, "SiteYes", "added", f"Flats not finished yet. Asks again on {db.nice(later)}")
    return stage(s["ws"], sid)

def remove(ws, sid):
    """Take a stage off the list for good. A raised demand stays, as the record of what buyers were asked to pay."""
    s = stage(ws, sid)
    if s["status"] == "raised": raise Refused("This demand is already raised, so the stage stays as your record.")
    db.run("DELETE FROM outbox WHERE stage_id=? AND sent_at IS NULL", sid)
    db.run("DELETE FROM messages WHERE stage_id=? AND ws=?", sid, ws)
    db.run("UPDATE people SET step=NULL, stage_id=NULL WHERE stage_id=? AND ws=?", sid, ws)
    if not db.run("DELETE FROM stages WHERE id=? AND ws=? AND status<>'raised'", sid, ws)[0]: raise Refused("This stage has already moved on.")
    return s

def cert_rule(ws): return db.row("SELECT cert FROM workspaces WHERE id=?", ws)["cert"] or "required"
def cert_ok(s):
    """The certificate is in, or this project does not hold the demand for it."""
    return bool(s["cert_file"]) or cert_rule(s["ws"]) != "required"

def demand(price, share): return round(price * share / 100, 6)

def set_amount(ws, sid, price, share, flats, who):
    """The CRM team corrects the demand. A raised stage keeps the amount it was raised for."""
    if stage(ws, sid)["status"] == "raised": raise Refused("This demand is already raised. Undo that first to change the amount.")
    db.run("UPDATE stages SET price=?, share=?, flats=?, amount=? WHERE id=? AND ws=? AND status<>'raised'", price, share, flats, demand(price, share), sid, ws)
    log(ws, sid, who, "amount", f"{share:g}% of ₹{round(price, 4):g} cr, {flats} flat{'s' if flats > 1 else ''}")
    return stage(ws, sid)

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
    for t in ("messages", "history", "calls", "delays", "outbox", "stages", "people"): db.run(f"DELETE FROM {t} WHERE ws=?", ws)
    db.run("DELETE FROM feedback WHERE ws=? AND sample=0", ws)
    db.run("UPDATE feedback SET ws=NULL WHERE ws=?", ws)       # what sample visitors told us stays, without the project
    db.run("DELETE FROM workspaces WHERE id=?", ws)
    for name in files: (db.folder() / "photos" / name).unlink(missing_ok=True)

def drop_old_samples(days=14):
    """Sample projects are thrown away after two weeks."""
    for w in db.rows("SELECT id FROM workspaces WHERE sample=1 AND created_at<?", db.day(-days)): delete_workspace(w["id"])

def sweep():
    """Delete files nothing points to any more. A day old, so a file just being saved is left alone."""
    kept = {x["name"] for x in db.rows("SELECT name FROM photos WHERE name IS NOT NULL")} | {x["cert_file"].split(":")[2] for x in db.rows("SELECT cert_file FROM stages WHERE cert_file LIKE '%:%:%'")}
    undo = " ".join(x["undo"] for x in db.rows("SELECT undo FROM calls WHERE undo IS NOT NULL"))
    for f in (db.folder() / "photos").iterdir():
        if f.name not in kept and f.name not in undo and f.stat().st_mtime < time.time() - 86400: f.unlink(missing_ok=True)

def last_delay(sid): return db.row("SELECT * FROM delays WHERE stage_id=? ORDER BY id DESC LIMIT 1", sid)

def drop_file(cert):
    if cert and cert.count(":") == 2: (db.folder() / "photos" / cert.split(":")[2]).unlink(missing_ok=True)

def photos(s): return db.rows("SELECT * FROM photos WHERE stage_id=? AND round=? ORDER BY id", s["id"], s["round"])

def log(ws, sid, who, action, detail=""):
    db.run("INSERT INTO history(ws,stage_id,at,who,action,detail,seq) VALUES(?,?,?,?,?,?,?)", ws, sid, db.stamp(), who, action, detail[:300], db.seq())

def past(d, label="date"):
    from . import checks       # checks needs Refused from here
    return checks.day(d, label)

def act(ws, sid, role, action, who=None, **data):
    """Do one action. role is 'siteyes' for the agent and the clock. Returns the stage after the change."""
    if action not in RULES:
        raise Refused("SiteYes cannot do that.")
    roles, steps = RULES[action]
    if role not in roles:
        raise Refused("Only the " + " or ".join("CRM team" for r in roles if r != "siteyes") + " can do that." if "crm" in roles else "Only the project manager's reply can do that.")
    s = stage(ws, sid)
    if s["status"] not in steps:
        raise Refused("This stage has already moved on.")
    new, detail = {}, ""

    if action in ("ask", "early"):
        new = {"status": "manager", "due": db.day(DAYS["manager"]), "blocked": None, "question": None, "note": None, "quiet_since": db.stamp(), "done_on": None, "ask_key": None, "draft": None, "picked": None}
        asked = people(ws, "manager", s["tower"])
        detail = f"{asked[0]['name'] + ', reply' if asked else 'Reply'} by {db.nice(new['due'])}" if action == "ask" else "The project manager wrote first"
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
        if not cert_ok(s):
            raise Refused("The architect's certificate is needed.")
        new = {"status": "crm", "due": db.day(DAYS["crm"]), "finished": finished.isoformat(), "sent_back": None, "question": None, "quiet_since": None, "draft": None}
        detail = f"Finished {db.nice(new['finished'])}"
    elif action == "delay":
        plan = past(data.get("plan"), "new date")
        if not db.today() <= plan <= date.fromisoformat(db.day(400)):
            raise Refused("The new date must be from today onwards.")
        # he named this day, so ask on it and not before
        new = {"status": "planned", "plan": plan.isoformat(), "ask_on": plan.isoformat(), "locked": 1, "due": None, "question": None, "note": None, "blocked": None, "quiet_since": None, "cert_file": None, "cert_no": None, "done_on": None, "ask_key": None, "draft": None, "picked": None, "round": s["round"] + 1}
        detail = f"New date {db.nice(new['plan'])}"
    elif action == "block":
        why = (data.get("why") or "").strip()[:200]
        if not why:
            raise Refused("Say what is stopping the work.")
        new = {"status": "blocked", "blocked": why, "due": None, "question": None, "quiet_since": None, "done_on": None, "ask_key": None, "draft": None, "picked": None}
        detail = why
    elif action == "send_back":
        why = (data.get("why") or "").strip()[:200]
        if not re.search(r"\w", why):
            raise Refused("Give a reason.")
        new = {"status": "manager", "due": db.day(DAYS["manager"]), "quiet_since": db.stamp(), "done_on": None, "ask_key": None, "draft": None, "picked": None, "sent_back": why, "finished": None, "cert_no": None,
               "cert_file": None, "note": None, "round": s["round"] + 1}
        if PICTURES.search(why): new.update(done_on=s["finished"], cert_file=s["cert_file"], cert_no=s["cert_no"])       # only the photos are wrong, so keep the rest
        detail = why
    elif action == "take_back":       # the project manager says it is not finished after all. The proof stays until he is clear
        new = {"status": "manager", "due": db.day(DAYS["manager"]), "quiet_since": db.stamp(), "done_on": None, "finished": None, "ask_key": None, "draft": None, "note": None, "picked": None}
    elif action == "raise":
        if not cert_ok(s) and not db.row("SELECT sample FROM workspaces WHERE id=?", ws)["sample"]: raise Refused("The architect's certificate has not come yet, and this project waits for it. You can change that in Account.")
        new = {"status": "raised", "due": None, "raised_at": db.stamp()}
    elif action == "unraise":
        new = {"status": "crm", "due": db.day(DAYS["crm"]), "raised_at": None}

    new.update(reminded=None, alerted=None)
    # the WHERE makes a second tap, or two people at once, change nothing
    changed, _ = db.run(f"UPDATE stages SET {','.join(k + '=?' for k in new)} WHERE id=? AND ws=? AND status=? AND round=?",
                        *new.values(), sid, ws, s["status"], s["round"])
    if not changed:
        raise Refused("This stage has already moved on.")
    if action == "send_back" and not new["cert_file"]: drop_file(s["cert_file"])        # after a delay the file waits for sweep(), so a call can be undone
    if action in ("delay", "block"):
        words = (data.get("words") or data.get("why") or "").strip()[:1000]
        db.run("INSERT INTO delays(ws,stage_id,at,old,new,kind,words,restart) VALUES(?,?,?,?,?,?,?,?)", ws, sid, db.stamp(), s["plan"], new.get("plan"), data.get("kind") or cause(words), words, data.get("restart"))
    log(ws, sid, who or {"siteyes": "SiteYes"}.get(role, "CRM team"), action, detail)
    for name in events.AFTER.get(action, ()): events.track(ws, name)
    return stage(ws, sid)
