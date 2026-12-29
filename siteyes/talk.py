"""What SiteYes says to each person, and what it does with their replies.
It does not know about Telegram: `send` is set by telegram.py, and the sample chat works without it."""
import os
from datetime import datetime, timedelta
from . import backup, db, events, flow, rules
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

def contact(s):
    """The project manager for this stage's tower."""
    found = flow.people(s["ws"], "manager", s["tower"])
    return next((p for p in found if p["chat_id"]), found[0] if found else None)

def announce(s, intro=""):
    """Ask the project manager. Records it when he cannot be reached."""
    p = contact(s)
    when = f"Please reply by {db.nice(s['due'])}." if s["due"] and s["due"] >= db.today().isoformat() else "Please reply today."
    text = (f"{intro + chr(10) if intro else ''}{'Sent back by the CRM team: ' + s['sent_back'] + chr(10) if s['sent_back'] else ''}Is {title(s)} finished?\n\nIf yes, send here:\n"
            f"• {flow.PHOTOS_NEEDED} photos: the whole floor, two close-ups and the building from outside\n• the architect's certificate: a PDF, or a photo captioned certificate\n• the date it finished\n\n"
            f"If not, tell me the new date and the reason.\n{when}")
    if p and (p["chat_id"] or sample(s["ws"])):
        if tell(p, text, s, (("Not finished", f"when:{s['id']}"), ("Blocked", f"why:{s['id']}"))): return True
        why = f"{p['name']} could not be reached on Telegram"
    else: why = f"{p['name']} has not joined Telegram yet" if p else "no project manager is added"
    db.run("UPDATE stages SET question=? WHERE id=?", f"Not delivered: {why}.", s["id"])
    flow.log(s["ws"], s["id"], "SiteYes", "not delivered", why)
    return False

def alert(s, text):
    """Tell the CRM team on Telegram, if they joined it. The website shows it either way."""
    for p in flow.people(s["ws"], "crm"):
        if p["chat_id"]: tell(p, text, s)

def said(p, s, text, photos=0):
    db.run("INSERT INTO messages(ws,person_id,stage_id,mine,text,photos,at) VALUES(?,?,?,1,?,?,?)", p["ws"], p["id"], s["id"], text[:1000], photos, db.stamp())

def reply(p, s, text="", photos=(), file=None):
    """The project manager answers. Photos are (file id, saved name). Call settle() once a batch is in.
    He may write before he is asked: then the stage opens early."""
    said(p, s, text, len(photos))
    if s["status"] in ("planned", "draft", "blocked"): s = act(s["ws"], s["id"], "siteyes", "early")
    if s["status"] != "manager": return tell(p, "Thank you, but this stage has already moved on.", s)
    if text or file or not flow.photos(s): events.track(s["ws"], "manager_replied")        # an album counts once
    for fid, name in list(photos)[:max(0, 10 - len(flow.photos(s)))]:
        db.run("INSERT INTO photos(stage_id,round,file_id,name) VALUES(?,?,?,?)", s["id"], s["round"], fid, name)
    new = {"quiet_since": db.stamp(), "alerted": None}
    if text: new["note"] = f"{s['note'] + ' / ' if s['note'] else ''}{text}"[-600:]
    if file:
        flow.drop_file(s["cert_file"])
        new["cert_file"] = file
    if file and rules.number(text): new["cert_no"] = rules.number(text)
    db.run(f"UPDATE stages SET {','.join(k + '=?' for k in new)} WHERE id=?", *new.values(), s["id"])

def step(p, value, sid=None):
    db.run("UPDATE people SET step=?, stage_id=COALESCE(?,stage_id) WHERE id=?", value, sid, p["id"])
    p["step"] = value

def tap(p, s, what):
    if s["status"] != "manager" or p["role"] != "manager": return tell(p, "This stage has already moved on.", s)
    if what in ("when", "why"):
        db.run("UPDATE stages SET quiet_since=?, alerted=NULL WHERE id=?", db.stamp(), s["id"])
        step(p, what, s["id"])
        return tell(p, "When will it be finished? Type a date, like 2 Jan, and the reason." if what == "when" else "What is stopping the work?", s)

def settle(p, sid, latest=""):
    """After his photos, files and words are in, choose one next action and do it."""
    s = db.row("SELECT * FROM stages WHERE id=?", sid)
    if not s or s["status"] != "manager": return None
    choice = agent.decide(p, s, latest)
    events.track(s["ws"], "agent_action", action=choice["action"], by=choice["by"])
    done = carry_out(p, s, choice)
    if choice.get("fallback"):
        db.run("UPDATE stages SET question=? WHERE id=?", "The AI was not available, so fixed rules handled the last reply. Please check it.", sid)
    return done

def words(p, s, latest):
    """What he said. When the latest message says nothing about the work (a certificate's caption, or "ok"),
    use what he said earlier today. Never an earlier day, because "today" has moved on."""
    if rules.read(latest)[0] or not s["note"]: return latest
    old = db.rows("SELECT text FROM messages WHERE person_id=? AND stage_id=? AND mine=1 AND text<>'' AND at>=? ORDER BY id DESC LIMIT 20", p["id"], s["id"], db.today().isoformat())
    return next((m["text"] for m in old if m["text"] in s["note"] and rules.read(m["text"])[0]), latest)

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
        alert(s, f"{title(s)} is delayed. New date {db.nice(s['plan'])}. {why}")
        tell(p, f"Noted: new date {db.nice(s['plan'])}. The CRM team can see it. I will ask you again on that day.", s)
    elif kind == "ready":
        s = act(ws, sid, "siteyes", "finish", finished=choice["date"])
        step(p, None)
        alert(s, f"{title(s)} is ready for demand.{money(s)} The photos and certificate are in SiteYes.")
        tell(p, f"Thank you. Finished {db.nice(s['finished'])}. The CRM team can raise the demand. If that date is wrong, tell them.", s)
    elif kind == "blocked":
        s = act(ws, sid, "siteyes", "block", why=choice["why"])
        step(p, None)
        alert(s, f"{title(s)} is blocked: {s['blocked']}.{money(s)}")
        tell(p, "Told the CRM team. When you have a new date, type it here.", s)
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
    for s in db.rows(real + "s.status='planned' AND s.ask_on<=?", day) + db.rows(real + "s.status='manager'"):
        try: daily(s, day)
        except Exception as e: print("Stage", s["id"], "skipped:", type(e).__name__, flush=True)     # one bad stage must not stop the rest

def daily(s, day):
    if s["status"] == "planned":
        if s["locked"]: announce(act(s["ws"], s["id"], "siteyes", "ask"))
        else: act(s["ws"], s["id"], "siteyes", "remind_me")
        return
    since = datetime.strptime(s["quiet_since"], "%Y-%m-%d %H:%M").replace(tzinfo=db.IST)
    p = contact(s)
    if since.date() < db.today() and s["reminded"] != day:
        db.run("UPDATE stages SET reminded=? WHERE id=?", day, s["id"])
        if announce(s, "Reminder:"): flow.log(s["ws"], s["id"], "SiteYes", "reminded", p["name"])
    if not s["alerted"] and db.now() - since >= timedelta(hours=flow.QUIET_HOURS): nobody(s, p)

def nobody(s, p):
    """One day without a reply: the CRM team should call."""
    db.run("UPDATE stages SET alerted=? WHERE id=?", db.stamp(), s["id"])
    name = p["name"] if p else "the project manager"
    flow.log(s["ws"], s["id"], "SiteYes", "no reply", f"No reply from {name} for 1 day")
    events.track(s["ws"], "no_reply")
    alert(s, f"No reply from {name} for 1 day about {title(s)}.{money(s)}\nPlease call{' ' + p['phone'] if p and p['phone'] else ''}. After the call, reply to this message with a voice note or a short text. I will log it and update the stage.")

from . import agent   # last, because the agent uses words() above
