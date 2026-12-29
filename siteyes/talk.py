"""What SiteYes says to each person, and what it does with their replies.
It does not know about Telegram: `send` is set by telegram.py, and the sample chat works without it."""
import os, re
from datetime import datetime, timedelta
from . import backup, db, events, flow, mail, rules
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
    amount = f"₹{round(s['amount'], 2):g} cr" if s["amount"] >= .1 else f"₹{round(s['amount'] * 100, 1):g} lakh"
    return f" {amount}{f' from {s['flats']} flat{'s' if s['flats'] > 1 else ''}' if s['flats'] else ''} is waiting."

def contact(s):
    """The project manager for this stage's tower."""
    found = flow.people(s["ws"], "manager", s["tower"])
    return next((p for p in found if p["chat_id"]), found[0] if found else None)

def press(s, buttons): return [(t, f"{d}:{s['id']}") for t, d in buttons]

def announce(s, intro=""):
    """Ask the project manager. Records it when he cannot be reached."""
    p = contact(s)
    when = f"Please reply by {db.nice(s['due'])}." if s["due"] and s["due"] >= db.today().isoformat() else "Please reply today."
    start = (intro + "\n" if intro else "") + (f"Sent back by the CRM team: {s['sent_back']}\n" if s["sent_back"] else "")
    if s["done_on"]:        # he already said it is finished, so ask only for what is left
        question, buttons = rules.next_question(len(flow.photos(s)), s["cert_file"], s["done_on"])
        text = f"{start}{title(s)}: {question}"
    else: text, buttons = f"{start}Is {title(s)} finished?\n{when}", (("Finished", "fin"), ("Not finished", "when"), ("Blocked", "why"))
    if p and (p["chat_id"] or sample(s["ws"])):
        if tell(p, text, s, press(s, buttons)): return True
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

REASONS = (("Material", "c-material"), ("Labour", "c-labour"), ("Drawings", "c-drawings"), ("Other", "c-other"))

def tap(p, s, what):
    if p["role"] != "manager": return tell(p, "This stage has already moved on.", s)
    if what == "c-done" or what in dict((d, t) for t, d in REASONS): return tap_reason(p, s, what[2:])
    if s["status"] != "manager": return tell(p, "This stage has already moved on.", s)
    db.run("UPDATE stages SET quiet_since=?, alerted=NULL WHERE id=?", db.stamp(), s["id"])
    if what == "fin":
        said(p, s, "Finished")
        step(p, None, s["id"])
        if s["done_on"]: return settle(p, s["id"])
        return tell(p, rules.next_question(0, None, None)[0], s, press(s, rules.WHEN))
    if what in ("d0", "d1"):
        said(p, s, "Today" if what == "d0" else "Yesterday")
        events.track(s["ws"], "manager_replied")
        db.run("UPDATE stages SET done_on=? WHERE id=?", db.day(0 if what == "d0" else -1), s["id"])
        step(p, None, s["id"])
        return settle(p, s["id"])
    if what == "when":
        step(p, "when", s["id"])
        return tell(p, "What is the new date? Type it, like 2 Jan.", s)
    if what == "why":
        step(p, "why", s["id"])
        return tell(p, "What is stopping the work? Tap one, or type it.", s, press(s, REASONS))

def ticked(s):
    """The reason buttons, with a tick on each one he chose."""
    chosen = ((flow.last_delay(s["id"]) or {}).get("kind") or "").split(",")
    return press(s, [("✓ " + t if d[2:] in chosen else t, d) for t, d in REASONS] + [("Done", "c-done")])

def tap_reason(p, s, kind):
    """He can tick several reasons. Each tick is saved at once, so nothing is lost if he never taps Done."""
    if s["status"] == "manager" and kind != "done":      # he tapped Blocked, and this is the first reason
        said(p, s, kind.title())
        events.track(s["ws"], "manager_replied")
        carry_out(p, s, {"action": "blocked", "why": kind.title(), "kind": kind, "reason": "The project manager tapped the reason."})
        step(p, "cause", s["id"])
        return tell(p, "You can tick more than one reason, then tap Done.", flow.stage(s["ws"], s["id"]))
    last = flow.last_delay(s["id"])
    if s["status"] not in ("planned", "blocked", "draft") or not last: return tell(p, "This stage has already moved on.", s)
    chosen = [k for k in (last["kind"] or "").split(",") if k]
    if kind == "done":
        if not chosen: return tell(p, "Tick at least one reason, or type it.", s)
        said(p, s, "Done")
        step(p, "more", s["id"])
        tell_reason(s)
        return tell(p, f"Noted: {flow.causes(last['kind']).lower()}. To add details, type them here.", s)
    chosen = [k for k in chosen if k != kind] if kind in chosen else chosen + [kind]
    db.run("UPDATE delays SET kind=? WHERE id=?", ",".join(d[2:] for _, d in REASONS if d[2:] in chosen) or None, last["id"])
    if s["status"] == "blocked": show_blocked(s)
    step(p, "cause", s["id"])

def same_delay(s):
    """The delay he is still talking about, if this new date only corrects or completes it."""
    last = flow.last_delay(s["id"])
    if not last: return None
    if not last["new"]: return last        # it was blocked, and this is the date for it
    opened = db.row("SELECT action FROM history WHERE stage_id=? AND action IN ('ask','early') ORDER BY id DESC LIMIT 1", s["id"])
    return last if last["at"] >= ago(120) and opened and opened["action"] == "early" else None

def join(old, new):
    """Keep one record for one delay: the first date, the newest date, and every reason he gave."""
    kinds = f"{old['kind'] or ''},{new['kind'] or ''}".split(",")
    kind = ",".join(d[2:] for _, d in REASONS if d[2:] in kinds) or None
    words = " / ".join(dict.fromkeys(w for w in (old["words"], new["words"]) if w and w.lower() not in ("other", *flow.CAUSES)))[:1000]
    db.run("DELETE FROM delays WHERE id=?", new["id"])
    db.run("DELETE FROM outbox WHERE delay_id=? AND sent_at IS NULL", old["id"])       # its date is out of date
    db.run("UPDATE delays SET new=?, kind=?, words=? WHERE id=?", new["new"], kind, words, old["id"])
    return old["old"], kind, words

def ago(minutes): return (db.now() - timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M")

def talking(options, text):
    """The stage he was writing about in the last half hour, unless he now names another one."""
    low = text.lower()
    for p, s in options:
        last = db.row("SELECT stage_id, at FROM messages WHERE person_id=? AND mine=1 ORDER BY id DESC LIMIT 1", p["id"])
        if not last or last["stage_id"] != s["id"] or last["at"] < ago(30): continue
        names = lambda x: {title(x).split(", ")[0].lower(), x["name"].lower().replace(" slab", "")}
        return None if any(n in low for _, o in options for n in names(o) - names(s)) else (p, s)

def show_blocked(s):
    d = flow.last_delay(s["id"])
    parts = [flow.causes(d["kind"]), "" if d["words"].lower() in flow.CAUSES or d["words"].lower() == "other" else d["words"]]
    db.run("UPDATE stages SET blocked=? WHERE id=?", ". ".join(x for x in parts if x) or "No reason given", s["id"])

def tell_reason(s):
    d = flow.last_delay(s["id"])
    alert(s, f"{title(s)}, reason: {flow.causes(d['kind'])}." + (f" {d['words']}" if d["words"] else ""))

def reason(p, text):
    """He types more about why, before or after ticking. Returns True when the message was that, and not other news."""
    if p["step"] not in ("cause", "more") or not text: return False
    s, last = db.row("SELECT * FROM stages WHERE id=?", p["stage_id"]), flow.last_delay(p["stage_id"])
    t, (kind, when) = rules.clean(text), rules.read(text)
    # "steel comes on 3 Jan" is a detail. "2 more days, labour short" and "slab by 8 Jan" are new dates
    news = kind == "later" and when and (not flow.cause(text) or re.search(rules.LENGTH, t) or re.search(r"slab|finish|complet|done|ready|ho ja|hoga|tak", t))
    news = news or kind == "finished" and re.search(rules.DONE, t) and not flow.cause(text)
    if not s or not last or s["status"] not in ("planned", "blocked") or news or not flow.cause(text) and len(text) < 8:
        step(p, None)
        return False
    said(p, s, text)
    chosen = {k for k in f"{last['kind'] or ''},{flow.cause(text) or ''}".split(",") if k} or {"other"}
    old = "" if last["words"].lower() in ("other", *flow.CAUSES) else last["words"]
    db.run("UPDATE delays SET kind=?, words=? WHERE id=?", ",".join(d[2:] for _, d in REASONS if d[2:] in chosen), f"{old + ' / ' if old else ''}{text}"[:1000], last["id"])
    if s["status"] == "blocked": show_blocked(s)
    step(p, "more", s["id"])
    tell_reason(s)
    late = re.search(rules.START, t) and (found := rules.find_date(t, True)) and found.isoformat() >= s["plan"]
    tell(p, "Added. The CRM team can see it." + (f"\nThe planned finish is still {db.nice(s['plan'])}. When will the work finish?" if late else ""), s)
    return True

def settle(p, sid, latest=""):
    """After his photos, files and words are in, choose one next action and do it."""
    s = db.row("SELECT * FROM stages WHERE id=?", sid)
    if not s or s["status"] != "manager": return None
    choice = agent.decide(p, s, latest)
    if choice["action"] == "move_date": choice["words"] = latest
    events.track(s["ws"], "agent_action", action=choice["action"], by=choice["by"])
    done = carry_out(p, s, choice)
    if choice.get("fallback"):
        db.run("UPDATE stages SET question=? WHERE id=?", "The AI was not available, so fixed rules handled the last reply. Please check it.", sid)
    return done

def carry_out(p, s, choice):
    """The only actions there are. act() refuses anything that is not allowed."""
    kind, why = choice["action"], choice.get("reason", "")
    ws, sid = s["ws"], s["id"]
    flow.log(ws, sid, "SiteYes", "chose: " + kind.replace("_", " "), why)
    if kind == "ask":
        if choice.get("date"): db.run("UPDATE stages SET done_on=? WHERE id=?", choice["date"], sid)
        s = flow.stage(ws, sid)
        db.run("UPDATE stages SET ask_key=? WHERE id=?", f"{agent.asked(s) + 1}:{agent.progress(s)}", sid)
        if s["done_on"] and len(flow.photos(s)) >= flow.PHOTOS_NEEDED and not s["cert_file"]: step(p, "cert", sid)       # the next picture is the certificate
        elif p["step"] == "cert": step(p, None)
        tell(p, choice["question"], s, press(s, choice.get("buttons") or ()))
    elif kind == "move_date":
        old, words, before = s["plan"], choice.get("why") or choice.get("words") or "", same_delay(s)
        known = flow.cause(words) or ("other" if choice.get("why") else None)      # "5 days more" is not a reason
        s = act(ws, sid, "siteyes", "delay", plan=choice["date"], words=words if known else "", kind=known)
        if before: old, known, words = join(before, flow.last_delay(sid))
        step(p, "more" if known else "cause", sid)
        alert(s, f"{title(s)} is delayed. Was {db.nice(old)}, now {db.nice(s['plan'])}.{f' {words or flow.causes(known)}' if known else ''}")
        mail.queue(s, "DELAYED", flow.last_delay(sid), choice.get("words") or words)
        tell(p, f"Noted: {title(s)}, new date {db.nice(s['plan'])}. The CRM team can see it, and I will ask you again on that day." + (f"\nReason: {flow.causes(known).lower()}. To add details, type them here." if before and known else "" if known else "\nWhat is the reason? Tick one or more, or type it."), s, () if known else ticked(s))
    elif kind == "ready":
        s = act(ws, sid, "siteyes", "finish", finished=choice["date"])
        step(p, None)
        alert(s, f"{title(s)} is ready for demand.{money(s)} The photos and certificate are in SiteYes.")
        mail.queue(s, "READY")
        tell(p, f"Thank you. Finished {db.nice(s['finished'])}. The CRM team can raise the demand. If that date is wrong, tell them.", s)
    elif kind == "blocked":
        s = act(ws, sid, "siteyes", "block", why=choice["why"], kind=choice.get("kind"))
        step(p, "more", sid)
        alert(s, f"{title(s)} is blocked: {s['blocked']}.{money(s)}")
        mail.queue(s, "BLOCKED", {"kind": flow.last_delay(sid)["kind"]}, s["blocked"])
        tell(p, "Told the CRM team. When you have a new date, type it here.", s)
    elif kind == "ask_crm":
        db.run("UPDATE stages SET question=?, ask_key=NULL WHERE id=?", choice["question"][:300], sid)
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
    flow.sweep()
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
    mail.queue(s, "NO REPLY", note=f"No reply from {name} for 1 day. Please call{' ' + p['phone'] if p and p['phone'] else ''}")
    alert(s, f"No reply from {name} for 1 day about {title(s)}.{money(s)}\nPlease call{' ' + p['phone'] if p and p['phone'] else ''}. After the call, reply to this message with a voice note or a short text. I will log it and update the stage.")

from . import agent   # last, because the agent uses words() above
