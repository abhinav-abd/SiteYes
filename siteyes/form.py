"""A delay, one question at a time: the reason, when work starts again, when it finishes. It needs no AI.
Before a finish date is known the answers wait in the stage's draft. After that they live on the delay itself."""
import json, re
from . import daily, db, events, flats, flow, rules, talk
from .flow import title

STEPS = ("cause", "restart", "finish", "change", "confirm", "more")       # what he was asked last. "more" means nothing is open, but he may add details
REASONS = (("Material", "c-material"), ("Labour", "c-labour"), ("Drawings", "c-drawings"), ("Other", "c-other"))
RESTART = (("Tomorrow", "r-1"), ("In 3 days", "r-3"), ("Not sure yet", "r-x"))       # asked only when work has stopped
CHECK = (("Change", "change"),)
CHANGE = (("Reason", "g-cause"), ("Start date", "g-restart"), ("Finish date", "g-finish"))
TAPS = ("c-", "r-", "e-", "g-", "u-", "change")

def kinds(*texts):
    """Joins lists like "material,labour" in one fixed order, or None."""
    found = ",".join(t or "" for t in texts).split(",")
    return ",".join(d[2:] for _, d in REASONS if d[2:] in found) or None

def words(*texts):
    """Joins what he typed. A bare "Labour" is already the reason."""
    return " / ".join(dict.fromkeys(t for t in texts if t and t.lower() not in ("other", *flow.CAUSES)))[:1000]

def reason(kind, said):
    """"Labour. Two gangs left". "Other" says nothing once he has told us what it is."""
    named = ",".join(k for k in (kind or "").split(",") if k != "other") if said else kind
    named = ",".join(k for k in (named or "").split(",") if k and not (said and k in said.lower()))        # "Labour strike" already says labour
    return ". ".join(x for x in (flow.causes(named), said) if x)

def fresh(s): return db.row("SELECT * FROM stages WHERE id=?", s["id"])

def sofar(s):
    if s["status"] == "manager": return json.loads(s["draft"] or "{}")
    d = flow.last_delay(s["id"]) or {}
    return {"kind": d.get("kind"), "words": d.get("words"), "restart": d.get("restart"), "finish": d.get("new")}

def put(s, **new):
    if s["status"] == "manager": return db.run("UPDATE stages SET draft=? WHERE id=?", json.dumps({**sofar(s), **new}), s["id"])
    db.run(f"UPDATE delays SET {','.join(k + '=?' for k in new)} WHERE id=?", *new.values(), flow.last_delay(s["id"])["id"])
    if s["status"] == "blocked":
        d = sofar(s)
        db.run("UPDATE stages SET blocked=? WHERE id=?", reason(d["kind"], words(d["words"])) or "No reason given", s["id"])

def starts(restart): return "" if not restart else "Work is going on." if restart == "now" else f"Work starts {db.nice(restart)}."

def buttons(s, step):
    """(label, what it does) for the question he was asked."""
    if step == "units": return flats.buttons(s)
    d = sofar(s)
    if step == "cause": return [("✓ " + t if k[2:] in (d.get("kind") or "").split(",") else t, k) for t, k in REASONS] + [("Done", "c-done")]
    if step == "finish": return [(f"{db.nice(day)} ({n})", f"e-{k}") for k, n, day in ((2, "2 days", after(d, 2)), (7, "1 week", after(d, 7)))]
    if step == "confirm": return list(CHECK)
    return list({"restart": RESTART, "change": CHANGE}.get(step, ()))

def after(d, n):
    r = d.get("restart")
    return db.day(n, r if r and r != "now" and r > db.day(0) else None)

QUESTION = {"cause": "What is the reason? Tick one or more, or type it.", "restart": "When will work start again? Tap one, or type a date.",
            "finish": "When will it finish? Tap one, or type a date.", "change": "What should I change?"}

WHAT = "What is the reason? Please type it in a few words, like: heavy rain."
NOTHING = r"(ok(ay)?|yes|no|ha+n?|ji|nahi|hmm+|thanks?|thank you)\W*"      # not a reason

def put_question(p, s, step, lead=""):
    talk.step(p, step, s["id"])
    if title(s) not in lead: lead = f"{title(s)}:" + (f"\n{lead}" if lead else "")       # he may have several open
    talk.tell(p, f"{lead}\n{QUESTION[step]}", s, talk.press(s, buttons(s, step)))

def ask(p, s, lead=""):
    """The next thing we do not know yet. When everything is in, he checks it."""
    s = fresh(s); d = sofar(s)
    restart, finish = d.get("restart"), d.get("finish")
    if not d.get("kind"): return put_question(p, s, "cause", lead)
    if not restart and s["status"] == "blocked": return put_question(p, s, "restart", lead)
    if not finish: return put_question(p, s, "finish", lead)
    if restart and restart != "now" and restart > finish: return put_question(p, s, "finish", f"Work starts {db.nice(restart)}, but the planned finish is {db.nice(finish)}.")
    talk.step(p, "confirm", s["id"])
    talk.tell(p, f"Noted: {title(s)}, new date {db.nice(finish)}.\nReason: {reason(d['kind'], words(d['words'])).lower() or 'not given'}.\n{starts(restart) + chr(10) if restart else ''}The CRM team can see it, and I will ask you again on {db.nice(finish)}.{'' if daily.more(p) else ' To add details, type them here.'}",
              s, talk.press(s, CHECK))

def alert(s):
    d = sofar(s)
    talk.alert(s, " ".join(x for x in (f"{title(s)}, reason: {reason(d['kind'], words(d['words']))}.", starts(d["restart"])) if x))

def filling(p, s): return s["status"] == "manager" and (s["draft"] or p["step"] in STEPS and p["stage_id"] == s["id"])

def tap(p, s, what):
    s = fresh(s)
    late = s["status"] == "planned" and (flow.last_delay(s["id"]) or {}).get("new")
    if what.startswith("u-"): return flats.tap(p, s, what[2:])
    if what.startswith("c-"): return tick(p, s, what[2:])
    if what not in [k for x in ("restart", "finish", "confirm", "change") for _, k in buttons(s, x)] or not (late or (filling(p, s) or s["status"] == "blocked") and what[:2] in ("r-", "e-")): return talk.tell(p, "This stage has already moved on.", s)
    label = next(t for x in ("restart", "finish", "confirm", "change") for t, k in buttons(s, x) if k == what)
    talk.said(p, s, label)
    if what == "r-x":
        talk.step(p, "more", s["id"])
        return talk.tell(p, "Thank you. When you know, type the date here." if s["status"] == "blocked" else "Noted. To add details, type them here.", s)
    if what.startswith("r-"): return started(p, s, "now" if what == "r-0" else db.day(int(what[2:])))
    if what.startswith("e-"): return commit(p, s, after(sofar(s), int(what[2:])))
    put_question(p, s, what if what == "change" else what[2:])

def tick(p, s, kind):
    """He can tick several reasons. Each tick is saved at once, so nothing is lost if he never taps Done."""
    if s["status"] == "manager" and not filling(p, s):       # he tapped Blocked, and this is the first reason
        if kind == "done": return talk.tell(p, "Tick at least one reason, or type it.", s)
        talk.said(p, s, kind.title())
        events.track(s["ws"], "manager_replied")
        talk.carry_out(p, s, {"action": "blocked", "why": kind.title(), "kind": kind, "reason": "The project manager tapped the reason.", "ticking": True})
        talk.step(p, "cause", s["id"])
        return talk.tell(p, f"{title(s)}:\n{WHAT}" if kind == "other" else "You can tick more than one reason, then tap Done.", fresh(s))
    if s["status"] not in ("planned", "blocked", "manager") or s["status"] != "manager" and not flow.last_delay(s["id"]): return talk.tell(p, "This stage has already moved on.", s)
    chosen = [k for k in (sofar(s).get("kind") or "").split(",") if k]
    if kind != "done":
        put(s, kind=kinds(*([k for k in chosen if k != kind] if kind in chosen else chosen + [kind])))
        talk.step(p, "cause", s["id"])
        return talk.tell(p, f"{title(s)}:\n{WHAT}", s) if kind == "other" and kind not in chosen else None
    if not chosen: return talk.tell(p, "Tick at least one reason, or type it.", s)
    talk.said(p, s, "Done")
    if s["status"] != "manager": alert(s)
    ask(p, s)

def started(p, s, restart):
    put(s, restart=restart)
    if s["status"] == "planned" and (restart == "now" or restart <= s["plan"]): talk.alert(s, f"{title(s)}: {starts(restart)[0].lower()}{starts(restart)[1:]}")
    ask(p, s)

def commit(p, s, finish, latest=""):
    """The finish date is known, so the delay is real. Changing it later corrects the same delay."""
    d = sofar(s)
    if (r := d.get("restart")) and r != "now" and r > finish: return put_question(p, s, "finish", f"{db.nice(finish)} is before work starts on {db.nice(r)}.")
    try:
        if s["status"] != "manager":
            s = flow.act(s["ws"], s["id"], "siteyes", "early")
            put(s, same=1)
        talk.carry_out(p, fresh(s), {"action": "move_date", "date": finish, "words": latest, "reason": f"The project manager gave a new date, {db.nice(finish)}."})
    except flow.Refused as no: talk.tell(p, str(no), s)

def typed(p, text):
    """He typed while a delay is being asked about. Returns True when that was an answer or a detail, and False when it is other news."""
    if p["step"] == "units": return flats.typed(p, text)
    if p["step"] not in STEPS or not text: return False
    s, step = db.row("SELECT * FROM stages WHERE id=?", p["stage_id"]), p["step"]
    t, cause, (kind, when), start, bare = rules.clean(text), flow.cause(text), rules.read(text), rules.restart(text), rules.only_date(text)
    if bare and re.search(rules.DONE, t): bare = False
    if bare and not start and step == "restart" and not re.search(rf"{rules.LATE}|{rules.ENDS}|\b(more|aur|lag\w*|take)\b", t): start = rules.iso(rules.find_date(t, True))
    elif bare and not start: kind, when = "later", rules.find_date(rules.about_finish(t), True)
    if step == "restart" and not start and re.search(rules.GOING, t): start = "now"
    # "steel comes on 3 Jan" is a detail. "2 more days, labour short" and "slab by 8 Jan" are new dates
    old = s and s["status"] == "planned" and step != "finish" and (flow.last_delay(s["id"]) or {"at": ""})["at"] < talk.ago(120)      # days later, so it is a new delay
    news = kind == "later" and when and not (start and bare and step == "restart") and (not cause or re.search(rules.LENGTH, t) or re.search(r"slab|finish|complet|done|ready|ho ja|hoga|tak|\bend", t))
    finished = kind == "finished" and re.search(rules.DONE, t) and not cause
    known = s and s["status"] in ("planned", "blocked", "manager") and (s["status"] == "manager" or flow.last_delay(s["id"])) and not (s["status"] == "manager" and step in ("confirm", "more"))
    if known and step == "cause" and sofar(s).get("kind") == "other" and not words(sofar(s).get("words")) and re.fullmatch(NOTHING, t):
        talk.tell(p, f"{title(s)}:\n{WHAT}", s)
        return True
    told = known and step == "cause" and "other" in (sofar(s).get("kind") or "") and len(text) > 2 and not re.fullmatch(NOTHING, t)      # "Rain", after he tapped Other
    if not known or finished or news and s["status"] != "manager" and (old or not bare) or not (cause or start or news) and len(text) < 8 and not told:
        talk.step(p, None)
        return False
    talk.said(p, s, text)
    if s["status"] == "manager":
        db.run("UPDATE stages SET quiet_since=?, alerted=NULL WHERE id=?", db.stamp(), s["id"])
        events.track(s["ws"], "manager_replied")
    if news and bare and not re.search(r"20\d\d", t) and (when - db.today()).days > 300:
        put_question(p, fresh(s), "finish", f"{rules.find_date(t, False).strftime('%-d %b')} is already over.")
        return True
    if news:
        if start: put(s, restart=start)
        commit(p, fresh(s), when.isoformat(), text)
        return True
    d = sofar(s)
    if cause or not start:
        put(s, kind=kinds((d.get("kind") or "").replace("other", "") if cause else d.get("kind"), cause) or "other", words=words(d.get("words"), text))
        if s["status"] != "manager": alert(fresh(s))
    if start: started(p, fresh(s), start)
    elif step == "cause": ask(p, s, "Added. The CRM team can see it." if s["status"] != "manager" else "Noted.")
    else:
        talk.tell(p, "Added. The CRM team can see it." if s["status"] != "manager" else "Added.", s)
    return True
