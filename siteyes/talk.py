"""What SiteYes says to each person, and what it does with their replies.
It does not know about Telegram: `send` is set by telegram.py, and the sample chat works without it."""
import os
from datetime import date
from . import backup, db, events, flow
from .flow import Refused, act, title

send = None          # send(person, text, buttons, photos, file) -> message id, or None if it failed

def sample(ws): return bool(db.row("SELECT sample FROM workspaces WHERE id=?", ws)["sample"])

def tell(p, text, s=None, buttons=(), photos=(), file=None):
    """Save the message and send it. Returns False if the person could not be reached."""
    pretend = sample(p["ws"])
    tg_id = send(p, text, buttons, photos, file) if send and p["chat_id"] and not pretend else None
    db.run("INSERT INTO messages(ws,person_id,stage_id,mine,text,photos,tg_id,at) VALUES(?,?,?,0,?,?,?,?)",
           p["ws"], p["id"], s and s["id"], text, len(photos), tg_id, db.stamp())
    return bool(tg_id) or pretend

def money(s):
    if not s["amount"]: return ""
    amount = f"₹{s['amount']:g} cr" if s["amount"] >= .1 else f"₹{s['amount'] * 100:g} lakh"
    return f" {amount}{f' from {s['flats']} flats' if s['flats'] else ''} is waiting."

def handler(s):
    """The person whose turn it is."""
    found = flow.people(s["ws"], s["status"], s["tower"]) if s["status"] in flow.WAITING else []
    return next((p for p in found if p["chat_id"]), found[0] if found else None)

def by(s, start): return f"{start} by {db.nice(s['due'])}." if s["due"] >= db.today().isoformat() else f"{start} today."

def announce(s, intro=""):
    """Tell the next person it is their turn. Records it when nobody can be reached."""
    p, name, photos = handler(s), title(s), flow.photos(s)
    intro = intro + "\n" if intro else ""
    if s["status"] == "engineer":
        back = f"Sent back: {s['sent_back']}\n" if s["sent_back"] else ""
        text = (f"{intro}{back}Is {name} finished?\nIf yes, send {flow.PHOTOS_NEEDED} photos and the date it finished: the whole floor, two close-ups and the "
                f"building from outside.\nIf not, tell me when it will be.\n{by(s, 'Please reply')}")
        extra = {"buttons": (("Not finished", f"when:{s['id']}"), ("Blocked", f"why:{s['id']}"))}
    elif s["status"] == "architect":
        text = (f"{intro}Can you certify {name}?\nFinished {db.nice(s['finished'])}.{money(s)}\nSend the signed certificate as a file or photo, with its number as the caption. {by(s, 'It is needed')}")
        extra = {"buttons": (("Send back", f"back:{s['id']}"),), "photos": photos}
    elif s["status"] == "vp":
        text = f"{intro}Is {name} complete?\nFinished {db.nice(s['finished'])}. Architect certified it, {s['cert_no']}.{money(s)}\n{by(s, 'Please answer')}"
        extra = {"buttons": (("Yes, approve", f"yes:{s['id']}"), ("Send back", f"back:{s['id']}")), "photos": photos, "file": s["cert_file"]}
    elif s["status"] == "crm":
        text, extra = f"{intro}{name} is ready for demand.{money(s)} The photos, certificate and approval are in SiteYes.", {}
    else:
        return True
    if p and (p["chat_id"] or sample(s["ws"])):
        if tell(p, text, s, **extra): return True
        why = f"{p['name']} could not be reached on Telegram"
    elif s["status"] == "crm": return True          # the CRM team sees it on the web page
    else: why = f"{p['name']} has not joined Telegram yet" if p else f"nobody is added as {s['status']}"
    db.run("UPDATE stages SET question=? WHERE id=?", f"Not delivered: {why}.", s["id"])
    flow.log(s["ws"], s["id"], "SiteYes", "not delivered", why)
    return False

def alert(s, text):
    for p in flow.people(s["ws"], "manager") + flow.people(s["ws"], "crm"):
        if p["chat_id"] or sample(s["ws"]): tell(p, text, s)

def said(p, s, text, photos=0):
    db.run("INSERT INTO messages(ws,person_id,stage_id,mine,text,photos,at) VALUES(?,?,?,1,?,?,?)", p["ws"], p["id"], s["id"], text[:1000], photos, db.stamp())

def reply(p, s, text="", photos=(), file=None):
    """A person answers about a stage. Photos are (file id, saved name). Call settle() once a batch is in."""
    said(p, s, text, len(photos))
    if s["status"] != p["role"]:
        return tell(p, "Thank you, but this stage has already moved on.", s)
    if p["role"] == "engineer":
        if text or not flow.photos(s): events.track(s["ws"], "engineer_replied")        # an album counts once
        room = 10 - len(flow.photos(s))
        for fid, name in list(photos)[:max(0, room)]:
            db.run("INSERT INTO photos(stage_id,round,file_id,name) VALUES(?,?,?,?)", s["id"], s["round"], fid, name)
        if text: db.run("UPDATE stages SET note=? WHERE id=?", f"{s['note'] + ' / ' if s['note'] else ''}{text}"[-600:], s["id"])
        return None
    try:
        if p["step"] == "back":
            if not text: return tell(p, "Please type the reason.", s)
            step(p, None)
            s = act(p["ws"], s["id"], p["role"], "send_back", who=p["name"], why=text)
            tell(p, "Told the engineer. I will bring it back to you.", s)
            return announce(s)
        if p["role"] == "architect":
            if file: db.run("UPDATE stages SET cert_file=? WHERE id=? AND status='architect'", file, s["id"])
            file = file or s["cert_file"]
            if not file: return tell(p, "Please send the signed certificate as a file or photo, with its number as the caption.", s)
            if not text: return tell(p, "Got the certificate. What is its number?", s)
            s = act(p["ws"], s["id"], "architect", "certify", who=p["name"], number=text, file=file)
            tell(p, "Thank you. Sent to the VP.", s)
            return announce(s)
        return tell(p, "Please tap Yes, approve or Send back.", s)
    except Refused as no:
        return tell(p, str(no), s)

def step(p, value, sid=None):
    db.run("UPDATE people SET step=?, stage_id=COALESCE(?,stage_id) WHERE id=?", value, sid, p["id"])
    p["step"] = value

def tap(p, s, what):
    """A button. Every one is checked again by act()."""
    if s["status"] != p["role"]: return tell(p, "This stage has already moved on.", s)
    try:
        if what == "yes":
            said(p, s, "Yes, approve")
            s = act(p["ws"], s["id"], p["role"], "approve", who=p["name"])
            step(p, None)
            tell(p, "Thank you. The CRM team can raise the demand.", s)
            return announce(s)
        if what in ("when", "why") and p["role"] == "engineer":
            step(p, what, s["id"])
            return tell(p, "When will it be finished? Type a date, like 2 Jan." if what == "when" else "What is stopping the work?", s)
        if what == "back" and p["role"] in ("architect", "vp"):
            step(p, "back", s["id"])
            return tell(p, "What is the reason?", s)
    except Refused as no:
        return tell(p, str(no), s)

def settle(p, sid, latest=""):
    """After an engineer's photos and words are in, choose one next action and do it."""
    s = db.row("SELECT * FROM stages WHERE id=?", sid)
    if not s or s["status"] != "engineer": return None
    choice = agent.decide(p, s, latest)
    events.track(s["ws"], "agent_action", action=choice["action"], by=choice["by"])
    done = carry_out(p, s, choice)
    if choice.get("fallback"):
        db.run("UPDATE stages SET question=? WHERE id=?", "The AI was not available, so fixed rules handled the last reply. Please check it.", sid)
    return done

def words(p, s, latest):
    """What the engineer said. Words from an earlier day are not reused, because "today" has moved on."""
    if latest: return latest
    old = db.rows("SELECT text, at FROM messages WHERE person_id=? AND stage_id=? AND mine=1 AND text<>'' ORDER BY id DESC LIMIT 1", p["id"], s["id"])
    return old[0]["text"] if old and s["note"] and old[0]["at"][:10] == db.today().isoformat() else ""

def carry_out(p, s, choice):
    """The only actions there are. act() refuses anything that is not allowed."""
    kind, why = choice["action"], choice.get("reason", "")
    ws, sid = s["ws"], s["id"]
    flow.log(ws, sid, "SiteYes", "chose: " + kind.replace("_", " "), why)
    if kind == "ask":
        tell(p, choice["question"], s)
    elif kind == "move_date":
        s = act(ws, sid, "siteyes", "delay", plan=choice["date"])
        step(p, None)
        tell(p, f"Noted: {db.nice(s['plan'])}. I will ask you again on that day.", s)
    elif kind == "pass_on":
        s = act(ws, sid, "siteyes", "finish", finished=choice["date"])
        step(p, None)
        ok = announce(s)
        tell(p, f"Noted: finished {db.nice(s['finished'])}. " + ("Sent to the architect. Tell the CRM team if that is wrong." if ok else "The architect has not joined yet, so the CRM team will follow up."), s)
    elif kind == "alert_manager":
        s = act(ws, sid, "siteyes", "block", why=choice["why"])
        step(p, None)
        alert(s, f"{title(s)} is blocked: {s['blocked']}.{money(s)}")
        tell(p, "Told the project manager and the CRM team.", s)
    elif kind == "ask_crm":
        db.run("UPDATE stages SET question=? WHERE id=?", choice["question"][:300], sid)
        alert(s, f"{title(s)}: SiteYes is not sure what to do. {choice['question']}")
        tell(p, "Thank you. The CRM team will check this with you.", s)
    else:
        raise Refused("SiteYes cannot do that.")
    return kind

def clock():
    """Safe to run as often as you like: asks, reminds and alerts at most once a day each."""
    day, hour = db.today().isoformat(), int(os.environ.get("REMINDER_HOUR", "9"))
    if db.now().hour < hour: return
    flow.drop_old_samples()
    backup.daily()
    real = "SELECT s.* FROM stages s JOIN workspaces w ON w.id=s.ws WHERE w.sample=0 AND "
    for s in db.rows(real + "s.status='planned' AND s.ask_on<=?", day) + db.rows(real + "s.status IN ('engineer','architect','vp') AND s.due<=?", day):
        try: daily(s, day)
        except Exception as e: print("Stage", s["id"], "skipped:", type(e).__name__, flush=True)     # one bad stage must not stop the rest

def daily(s, day):
    if s["status"] == "planned":
        if s["locked"]: announce(act(s["ws"], s["id"], "siteyes", "ask"))
        else: act(s["ws"], s["id"], "siteyes", "remind_me")
        return
    if s["reminded"] != day:
        db.run("UPDATE stages SET reminded=? WHERE id=?", day, s["id"])
        if announce(s, "Reminder:" if s["due"] == day else f"Reminder, this was due {db.nice(s['due'])}:"): flow.log(s["ws"], s["id"], "SiteYes", "reminded", (handler(s) or {}).get("name", ""))
    gone = (db.today() - date.fromisoformat(s["due"])).days
    if gone > 0 and s["alerted"] != s["due"] and agent.late(s, gone) == "alert_manager":
        db.run("UPDATE stages SET alerted=? WHERE id=?", s["due"], s["id"])
        alert(s, f"{title(s)} is late with the {({'vp': 'VP'}).get(s['status'], s['status'])}. It was due {db.nice(s['due'])}.{money(s)}")

from . import agent   # last, because the agent uses words() above
