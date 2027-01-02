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
    if s and p["role"] == "manager" and title(s) not in text: text = f"{title(s)}:\n{text}"       # he may have several stages
    if not pretend: text = told(p, text)
    tg_id = send(p, text, buttons, photos, file) if send and p["chat_id"] and not pretend else None
    db.run("INSERT INTO messages(ws,person_id,stage_id,mine,text,photos,tg_id,at,who,seq) VALUES(?,?,?,0,?,?,?,?,?,?)",
           p["ws"], p["id"], s and s["id"], text, len(photos), tg_id, db.stamp(), p["name"], db.seq())
    return bool(tg_id) or pretend

def told(p, text):
    """One phone can be two project managers, or two projects. Then each message says who it is for."""
    others = p["chat_id"] and db.rows("SELECT * FROM people WHERE chat_id=? AND id<>?", p["chat_id"], p["id"])
    if not others: return text
    hi, work = text.startswith("Hi "), db.row("SELECT name FROM workspaces WHERE id=?", p["ws"])["name"]
    who = p["role"] == "manager" and not hi and any(x["role"] == "manager" and x["name"].lower() != p["name"].lower() for x in others)
    where = any(x["ws"] != p["ws"] for x in others) and work not in text
    return (f"For {', '.join(x for x in (p['name'] if who else '', work if where else '') if x)}:\n" if who or where else "") + text

def money(s):
    if not s["amount"]: return ""
    amount = f"₹{round(s['amount'], 2):g} cr" if s["amount"] >= .1 else f"₹{round(s['amount'] * 100, 1):g} lakh"
    return f" {amount}{f' from {s['flats']} flat{'s' if s['flats'] > 1 else ''}' if s['flats'] else ''} is waiting."

def contact(s):
    """The project manager for this stage's tower."""
    found = flow.people(s["ws"], "manager", s["tower"])
    return next((p for p in found if p["chat_id"]), found[0] if found else None)

def press(s, buttons): return [(t, f"{d}:{s['id']}") for t, d in buttons]

def unsent(s, p):
    """Why the question is not with the project manager, as things are now: nobody for this tower ("none"), not on Telegram ("join"),
    Telegram failed ("retry"), or someone else was asked and he took over ("new"). None when he has it."""
    if s["status"] != "manager" or sample(s["ws"]): return None
    if not p: return "none"
    if not p["chat_id"]: return "join"
    if (s["question"] or "").startswith("Not delivered"): return "retry"
    return "new" if s["sent_to"] and s["sent_to"] != str(p["id"]) else None

def reached(s, p):
    """He has the question. If he did not have it before, his day to answer starts now."""
    if unsent(s, p):
        db.run("UPDATE stages SET question=NULL, alerted=NULL, quiet_since=?, due=? WHERE id=? AND status='manager'", db.stamp(), db.day(flow.DAYS["manager"]), s["id"])
        flow.log(s["ws"], s["id"], "SiteYes", "delivered", p["name"])
    db.run("UPDATE stages SET sent_to=? WHERE id=?", str(p["id"]), s["id"])

def announce(s, intro="", later=False):
    """Ask the project manager. Records it when he cannot be reached."""
    p = contact(s)
    if p and p["step"] in (*form.STEPS, "fin"): step(p, None)       # a new question replaces the open one
    if p and p["chat_id"] and unsent(s, p): s = {**s, "due": db.day(flow.DAYS["manager"])}
    when = f"Please reply by {db.nice(s['due'])}." if s["due"] and s["due"] >= db.today().isoformat() else "Please reply today."
    stuck = flow.last_delay(s["id"])
    if stuck and not stuck["new"] and not s["done_on"] and not s["sent_back"]: intro = "\n".join(x for x in (intro, f"You told me it is blocked{': ' + form.reason(stuck['kind'], form.words(stuck['words'])).lower() if stuck['kind'] and form.reason(stuck['kind'], form.words(stuck['words'])) else ''}.") if x)
    start = (intro + "\n" if intro else "") + (f"Sent back by the CRM team: {s['sent_back']}\n" if s["sent_back"] else "")
    if s["done_on"]:        # he already said it is finished, so ask only for what is left
        question, buttons = rules.next_question(len(flow.photos(s)), flow.cert_ok(s), s["done_on"], s["name"])
        text = f"{start}{title(s)}: {question}"
    else: text, buttons = f"{start}Is {title(s)} finished?\n{when}", (("Finished", "fin"), ("Not yet", "when"), ("Blocked", "why"))
    if later: buttons = (*buttons, ("Later", "later"))
    if p and (p["chat_id"] or sample(s["ws"])):
        if tell(p, text, s, press(s, buttons)):
            reached(s, p)
            return True
        why = f"{p['name']} could not be reached on Telegram"
    else: why = f"{p['name']} has not joined Telegram yet" if p else "No project manager was added yet"
    db.run("UPDATE stages SET question=? WHERE id=?", f"Not delivered: {why}.", s["id"])
    flow.log(s["ws"], s["id"], "SiteYes", "not delivered", why)
    return False

def alert(s, text, **about):
    """Tell the CRM team on Telegram, if they joined it. The website shows it either way."""
    for p in flow.people(s["ws"], "crm"):
        if p["chat_id"]: tell(p, ("For the CRM team:\n" if both(p) else "") + text, about.get("about", s))

def both(p):
    """One phone is the CRM team and the project manager, as in a trial. Then each message has to say who it is for."""
    return bool(p["chat_id"] and db.row("SELECT 1 FROM people WHERE ws=? AND chat_id=? AND role='manager'", p["ws"], p["chat_id"]))

def said(p, s, text, photos=0):
    db.run("INSERT INTO messages(ws,person_id,stage_id,mine,text,photos,at,who,seq) VALUES(?,?,?,1,?,?,?,?,?)", p["ws"], p["id"], s["id"], text[:1000], photos, db.stamp(), p["name"], db.seq())

def reply(p, s, text="", photos=(), file=None):
    """The project manager answers. Photos are (file id, saved name). Call settle() once a batch is in.
    He may write before he is asked: then the stage opens early."""
    if text or photos or file: said(p, s, text or ("Certificate" if file else ""), len(photos))
    if s["status"] in ("planned", "draft", "blocked"): s = act(s["ws"], s["id"], "siteyes", "early")
    if s["status"] != "manager": return tell(p, "Thank you, but this stage has already moved on.", s)
    if text or file or not flow.photos(s): events.track(s["ws"], "manager_replied")        # an album counts once
    for fid, name in list(photos)[:max(0, 10 - len(flow.photos(s)))]:
        db.run("INSERT INTO photos(stage_id,round,file_id,name) VALUES(?,?,?,?)", s["id"], s["round"], fid, name)
    new = {"quiet_since": db.stamp(), "alerted": None, "question": None, "sent_to": str(p["id"])}        # an older "please check" was about what he wrote before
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
    if p["role"] != "manager": return tell(p, "This stage has already moved on.", s)
    if what.startswith(form.TAPS): return form.tap(p, s, what)
    if s["status"] != "manager": return tell(p, "This stage has already moved on.", s)
    db.run("UPDATE stages SET quiet_since=?, alerted=NULL WHERE id=?", db.stamp(), s["id"])
    if what == "fin":
        said(p, s, "Finished")
        step(p, "fin", s["id"])
        if flats.open_(s): return flats.ask(p, s)
        if s["done_on"]: return settle(p, s["id"])
        return tell(p, f"{title(s)}:\n{rules.next_question(0, None, None)[0]}", s, press(s, rules.WHEN))
    if what in ("d0", "d1"):
        if s["done_on"]: return tell(p, f"I already noted that {title(s)} finished on {db.nice(s['done_on'])}. If that is wrong, type the right date, like: finished 1 Jan.", s)
        said(p, s, "Today" if what == "d0" else "Yesterday")
        events.track(s["ws"], "manager_replied")
        db.run("UPDATE stages SET done_on=? WHERE id=?", db.day(0 if what == "d0" else -1), s["id"])
        step(p, None, s["id"])
        return settle(p, s["id"])
    if what == "when":
        db.run("UPDATE stages SET done_on=NULL WHERE id=?", s["id"])
        said(p, s, "Not yet")
        return form.ask(p, s, title(s) + ":")
    if what == "why":
        step(p, "why", s["id"])
        return tell(p, f"{title(s)}:\nWhat is stopping the work? Tap one, or type it.", s, press(s, form.REASONS))

def same_delay(s):
    """The delay he is still talking about, if this new date only corrects or completes it."""
    last = flow.last_delay(s["id"])
    if not last: return None
    if form.sofar(s).get("same"): return last
    if not last["new"]: return last        # it was blocked, and this is the date for it
    opened = db.row("SELECT action FROM history WHERE stage_id=? AND action IN ('ask','early') ORDER BY id DESC LIMIT 1", s["id"])
    return last if last["at"] >= ago(120) and opened and opened["action"] == "early" else None

def join(old, new):
    """Keep one record for one delay: the first date, the newest date, and every reason he gave."""
    kind, words, restart = form.kinds(old["kind"], new["kind"]), form.words(old["words"], new["words"]), new["restart"] or old["restart"]
    db.run("DELETE FROM delays WHERE id=?", new["id"])
    db.run("DELETE FROM outbox WHERE delay_id=? AND sent_at IS NULL", old["id"])       # its date is out of date
    db.run("UPDATE delays SET new=?, kind=?, words=?, restart=? WHERE id=?", new["new"], kind, words, restart, old["id"])
    return old["old"]

def ago(minutes): return (db.now() - timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M")

def talking(options, text):
    """The stage he was writing about in the last half hour, unless he now names another one."""
    low = text.lower()
    for p, s in options:
        last = db.row("SELECT stage_id, at FROM messages WHERE person_id=? AND mine=1 ORDER BY id DESC LIMIT 1", p["id"])
        if not last or last["stage_id"] != s["id"] or last["at"] < ago(30): continue
        names = lambda x: {title(x).split(", ")[0].lower(), x["name"].lower().replace(" slab", "")}
        return None if any(n in low for _, o in options for n in names(o) - names(s)) else (p, s)

_FLOOR = r"\b(\d{1,3}) ?(?:st|nd|rd|th)? ?(?:floor|flr|manzil|mazla|majla|mala)\b|\b(\d{1,3})(?:st|nd|rd|th) slab\b"

def named(options, text):
    """The stages his words name, by floor, tower or work. None when he names nothing, and an empty list when it is not one of these."""
    low = rules.clean(text)
    floors = {int(a or b) for a, b in re.findall(_FLOOR, low)}
    strange = re.search(r"\b(?:tower|block|wing) ([a-z]|\d{1,2})\b", low)
    if strange and strange[1] not in {re.sub(r"^(tower|block|wing) ?", "", s["tower"].lower()) for _, s in options}: return []
    said_tower = {t for t in {s["tower"].lower() for _, s in options} if re.search(rf"\b(tower|block|wing) ?{re.escape(re.sub(r'^(tower|block|wing) ?', '', t))}\b", low)}
    work = lambda s: re.sub(r"^(\d+\w\w|ground) floor ", "", s["name"].lower())
    works = {work(s) for _, s in options if len(work(s)) > 4 and work(s) in low} - {"slab"}
    if not floors and not said_tower and not works: return None
    floor = lambda s: (m := re.search(r"(\d+)\w\w floor", s["name"].lower())) and int(m[1])
    return [(p, s) for p, s in options if (not floors or floor(s) in floors) and (not said_tower or s["tower"].lower() in said_tower) and (not works or work(s) in works)]

_KIND = r"(?:tower|block|wing)"
def bare(tower): return re.sub(rf"^{_KIND} ?", "", tower.lower()).strip()
def tokens(s): return {w for w in re.findall(r"[a-z]{4,}", re.sub(r"^(\d+\w\w|ground) floor ", "", s["name"].lower()).split(", flat")[0])} - {"floor", "tower", "with"}

def addressed(options, text):
    """The stages he means when he names the tower: "Tower 1 lift drawing pending", "A wing 2 din lagega". None when he names no tower.
    An empty list: he names a tower, but no stage of it fits."""
    low, towers = rules.clean(text), {bare(s["tower"]) for _, s in options} - {""}
    if not towers: return None
    one = "|".join(map(re.escape, sorted(towers, key=len, reverse=True)))
    hits = [x for x in re.finditer(rf"\b{_KIND}[ -]?({one})\b|\b({one})[ -]wing\b", low)]
    if not hits or len(low[:hits[0].start()].split()) > 2: return None         # "labour shifted to tower A" is only a detail
    said = {x[1] or x[2] for x in hits}
    floors = {int(a or b) for a, b in re.findall(_FLOOR, low)}
    floor = lambda s: (m := re.search(r"(\d+)\w\w floor", s["name"].lower())) and int(m[1])
    found = [x for x in options if bare(x[1]["tower"]) in said and (not floors or floor(x[1]) in floors)]
    words = set(re.findall(r"[a-z]{4,}", low)); best = max((len(tokens(s) & words) for _, s in found), default=0)
    if not best and not floors and len(towers) == 1: return None          # one tower only, so its name says nothing
    return [x for x in found if len(tokens(x[1]) & words) == best]

def only_name(s, text):
    """"Tower A" or "7th floor slab ka", as an answer to "Which stage is this about?"."""
    left = re.sub(_FLOOR, " ", rules.clean(text))
    return not set(re.findall(r"[^\W_]+", left)) - set(re.findall(r"[^\W_]+", s["name"].lower())) - {bare(s["tower"]), *"tower block wing floor slab ka ki ke ko wala wali the for about it is its hai ye yeh this one".split()}

def noted(p, s):
    """We told him about a call note on this stage, and he has not written about the stage since."""
    last = db.row("SELECT id FROM messages WHERE person_id=? AND stage_id=? AND mine=0 AND at>=? AND text LIKE '% noted this from your call%' ORDER BY id DESC LIMIT 1", p["id"], s["id"], ago(2 * 24 * 60))
    return bool(last and calls_last(s["id"]) and not db.row("SELECT 1 FROM messages WHERE person_id=? AND stage_id=? AND mine=1 AND id>?", p["id"], s["id"], last["id"]))

def calls_last(sid): return db.row("SELECT 1 FROM calls WHERE stage_id=? LIMIT 1", sid)

def exact(s, text):
    """He wrote the tower and the floor or work, like "Tower 1 6th floor plumbing finished today". Then there is nothing to ask."""
    low, tower = rules.clean(text), re.sub(r"^(tower|block|wing) ?", "", s["tower"].lower())
    floor, work = re.search(r"(\d+)\w\w floor", s["name"].lower()), re.sub(r"^(\d+\w\w|ground) floor ", "", s["name"].lower())
    return bool(re.search(rf"\b(tower|block|wing) ?{re.escape(tower)}\b", low) and (not floor or floor[1] in [a or b for a, b in re.findall(_FLOOR, low)]) and work in low)

def settle(p, sid, latest=""):
    """After his photos, files and words are in, choose one next action and do it."""
    s = db.row("SELECT * FROM stages WHERE id=?", sid)
    if not s or s["status"] != "manager": return None
    if flats.open_(s):      # which flats, before anything else about finished work
        done = rules.read(latest)[0] == "finished" and rules.read(latest)
        if done and done[1] and done[1] <= db.today(): db.run("UPDATE stages SET done_on=? WHERE id=?", done[1].isoformat(), sid)
        if done and flats.named(s, latest): return flats.settle(p, flow.stage(s["ws"], sid), flats.named(s, latest))
        if done or not latest and flow.photos(s): return flats.ask(p, s)
    choice = agent.decide(p, s, latest)
    if choice["action"] == "move_date" or choice.get("form"): choice["words"] = latest
    events.track(s["ws"], "agent_action", action=choice["action"], by=choice["by"])
    done = carry_out(p, s, choice)
    if choice.get("fallback"):
        db.run("UPDATE stages SET question=? WHERE id=?", "The AI was not available, so fixed rules handled the last reply. Please check it.", sid)
    return done

def carry_out(p, s, choice):
    """The only actions there are. act() refuses anything that is not allowed."""
    kind, why = choice["action"], choice.get("reason", "")
    ws, sid = s["ws"], s["id"]
    flow.log(ws, sid, "SiteYes AI" if choice.get("by") == "ai" else "SiteYes", "chose: " + kind.replace("_", " "), why)
    if kind == "ask":
        if choice.get("date"): db.run("UPDATE stages SET done_on=? WHERE id=?", choice["date"], sid)
        s = flow.stage(ws, sid)
        db.run("UPDATE stages SET ask_key=? WHERE id=?", f"{agent.asked(s) + 1}:{agent.progress(s)}", sid)
        if s["done_on"] and len(flow.photos(s)) >= flow.PHOTOS_NEEDED and not flow.cert_ok(s): step(p, "cert", sid)       # the next picture is the certificate
        elif p["step"] == "cert": step(p, None)
        if choice.get("form"):      # it is late, but he did not say until when
            db.run("UPDATE stages SET done_on=NULL WHERE id=?", sid); s = flow.stage(ws, sid)
            d, why = form.sofar(s), flow.cause(choice["words"])
            form.put(s, kind=form.kinds(d.get("kind"), why), words=form.words(d.get("words"), choice["words"] if why else ""), restart=rules.restart(choice["words"]) or d.get("restart"))
            return form.ask(p, s)
        # he may have several stages, so name the one we ask about, and say back the date we took
        words = choice["question"].replace("Is it finished?", f"Is {title(s)} finished?", 1)
        if title(s) not in words: words = f"{title(s)}{', finished ' + db.nice(s['done_on']) + '.' if s['done_on'] and choice.get('date') else ':'}\n{words}"
        tell(p, words, s, press(s, (*(choice.get("buttons") or ()), *((("Later", "later"),) if daily.more(p) else ()))))
    elif kind == "move_date":
        old, before, d, latest = s["plan"], same_delay(s), form.sofar(s), choice.get("words") or ""
        words = choice.get("why") or latest
        known = flow.cause(words) or ("other" if choice.get("why") else None)      # "5 days more" is not a reason
        restart = choice.get("restart") or rules.restart(latest) or d.get("restart")
        s = act(ws, sid, "siteyes", "delay", plan=choice["date"], words=form.words(d.get("words"), words if known else ""), kind=form.kinds(d.get("kind"), known), restart=restart)
        if before: old = join(before, flow.last_delay(sid))
        now = flow.last_delay(sid)
        if now["restart"] and now["restart"] != "now" and now["restart"] > s["plan"]: form.put(s, restart=None)       # an old start date that no longer fits
        now = flow.last_delay(sid)
        alert(s, " ".join(x for x in (f"{title(s)} is delayed. Was {db.nice(old)}, now {db.nice(s['plan'])}.", (form.words(now["words"]) or flow.causes(now["kind"])).rstrip(". ") + "." if now["words"] or now["kind"] else "", form.starts(now["restart"])) if x))
        mail.queue(s, "DELAYED", now, latest or words)
        form.ask(p, s, f"Noted: {title(s)}, new date {db.nice(s['plan'])}. The CRM team can see it, and I will ask you again on that day.")
    elif kind == "ready":
        if flats.open_(s): return flats.ask(p, s)
        s = act(ws, sid, "siteyes", "finish", finished=choice["date"])
        step(p, None)
        alert(s, f"{title(s)} is ready for demand.{money(s)} The photos{' and certificate' if s['cert_file'] else ''} are in SiteYes.")
        mail.queue(s, "READY")
        tell(p, f"Thank you. {title(s)} finished {db.nice(s['finished'])}. The CRM team can raise the demand. If that date is wrong, tell them." + ("\nPlease send the architect's certificate here when you have it." if (later := not s["cert_file"] and flow.cert_rule(ws) == "later") else ""), s)
        if later: step(p, "cert", sid)
    elif kind == "blocked":
        s = act(ws, sid, "siteyes", "block", why=choice["why"], kind=choice.get("kind"))
        alert(s, f"{title(s)} is blocked{'' if s['blocked'] == 'Other' else ': ' + s['blocked']}.{money(s)}")
        mail.queue(s, "BLOCKED", {"kind": flow.last_delay(sid)["kind"]}, s["blocked"])
        if not choice.get("ticking"): form.ask(p, s, "Told the CRM team.")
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
    todo = {"ask": [], "remind": [], "call": []}
    for s in db.rows(real + "s.status='planned' AND s.ask_on<=?", day) + db.rows(real + "s.status='manager'") + db.rows(real + "s.status='blocked'"):
        try: due(s, day, todo)
        except Exception as e: print("Stage", s["id"], "skipped:", type(e).__name__, flush=True)     # one bad stage must not stop the rest
    people = {}
    for what, found in todo.items():
        for s in found:
            p = contact(s)
            people.setdefault(p and p["id"], (p, {"ask": [], "remind": [], "call": []}))[1][what].append(s)
    for p, mine in people.values():
        try:
            reached = daily.ask(p, mine["remind"] + mine["ask"], "Reminder:" if mine["remind"] and not mine["ask"] else "") if mine["ask"] or mine["remind"] else []
            for s in mine["remind"]:
                if s in reached: flow.log(s["ws"], s["id"], "SiteYes", "reminded", p["name"])
            if mine["call"]: daily.nobody(p, mine["call"])
        except Exception as e: print("Daily message failed:", type(e).__name__, flush=True)

def due(s, day, todo):
    """What this stage needs today. The messages go out together, one for each project manager."""
    if s["status"] == "planned":
        if s["locked"]: todo["ask"].append(act(s["ws"], s["id"], "siteyes", "ask"))
        else: act(s["ws"], s["id"], "siteyes", "remind_me")
        return
    if s["status"] == "blocked":        # work starts again today, or nobody has said anything for 2 days
        d = flow.last_delay(s["id"])
        if d and (d["restart"] <= day if (d["restart"] or "now") != "now" else d["at"] <= ago(2 * 24 * 60)): todo["ask"].append(act(s["ws"], s["id"], "siteyes", "ask"))
        return
    since = datetime.strptime(s["quiet_since"], "%Y-%m-%d %H:%M").replace(tzinfo=db.IST)
    p = contact(s)
    if since.date() < db.today() and s["reminded"] != day:
        db.run("UPDATE stages SET reminded=? WHERE id=?", day, s["id"])
        todo["remind"].append(s)
    if not s["alerted"] and db.now() - since >= timedelta(hours=flow.QUIET_HOURS):
        nobody(s, p)
        todo["call"].append(s)

def silent(p, name, s=None):
    if s and s["done_on"] and p and p["chat_id"] and (need := rules.missing(len(flow.photos(s)), flow.cert_ok(s))): return f"{name} said it is finished, but has not sent {need} for 1 day"
    return f"No reply from {name} for 1 day" if p and p["chat_id"] else f"{p['name']} has not joined Telegram yet, so there is no reply" if p else "No project manager is added, so there is no reply"

def take_back(p, s, text):
    """He said it was finished, and now says it is not. The demand must wait, and the CRM team has to know."""
    said(p, s, text)
    if s["status"] == "raised":
        db.run("UPDATE stages SET question=? WHERE id=?", f"{p['name']} now says this is not right: “{text[:200]}”", s["id"])
        flow.log(s["ws"], s["id"], p["name"], "taken back", text)
        alert(s, f"{title(s)}: the demand is raised, but {p['name']} now says: “{text[:300]}”. Please call and check.")
        return tell(p, f"I told the CRM team what you wrote about {title(s)}. The demand is already raised, so they will call you.", s)
    s = act(s["ws"], s["id"], "siteyes", "take_back", who=p["name"], why=text)
    alert(s, f"{title(s)} is not finished after all. Please do not raise the demand. {p['name']} wrote: “{text[:300]}”")
    mail.queue(s, "CORRECTED", note=f"Not finished after all. {text[:200]}")
    db.run("UPDATE stages SET sent_to=?, question=? WHERE id=?", str(p["id"]), f"{p['name']} says it is not finished after all: “{text[:200]}”", s["id"])
    return settle(p, s["id"], text if rules.read(text)[0] in ("later", "blocked") else "not finished")

def disputed(p, text):
    """The stage of a call note he says is wrong: the note is the last thing we told him, and nothing has happened since."""
    if not re.search(rules.WRONG, rules.clean(text)): return None
    last = db.row("SELECT * FROM messages WHERE person_id=? AND mine=0 ORDER BY id DESC LIMIT 1", p["id"])
    return db.row("SELECT * FROM stages WHERE id=?", last["stage_id"]) if last and last["stage_id"] and " noted this from your call" in last["text"] else None

def dispute(p, s, text):
    """He did not say what the call note says. His word counts, so the note is taken back where it still can be."""
    from . import calls       # calls uses this module
    said(p, s, text)
    c = calls.last(s["id"])
    flow.log(s["ws"], s["id"], p["name"], "disputed", text)
    back = bool(c and calls.can_undo(s, c))
    if back: s = calls.undo(s, p["name"], quiet=True)
    db.run("UPDATE stages SET quiet_since=CASE WHEN status='manager' THEN ? ELSE quiet_since END, alerted=NULL WHERE id=?", db.stamp(), s["id"])       # he has just written
    db.run("UPDATE stages SET question=? WHERE id=?", f"{p['name']} says the call note is wrong: “{text[:200]}”", s["id"])
    alert(s, f"{title(s)}: {p['name']} says the call note is wrong. He wrote: “{text[:300]}”" + (f"\nThe note is taken back. The date is {db.nice(s['plan'])} again." if back else "\nPlease call and check."))
    kind, when = rules.read(text)
    if kind and back and s["status"] in ("planned", "draft", "blocked", "manager") and (when or kind == "finished"):
        reply(p, s, ""); return settle(p, s["id"], text)
    if back and s["status"] == "manager": return tell(p, f"I took that note back and told the CRM team. Is {title(s)} finished?", s, press(s, (("Finished", "fin"), ("Not yet", "when"), ("Blocked", "why"))))
    return tell(p, f"I told the CRM team{' and took that note back' if back else ''}. What is right for {title(s)}? Type it here, like: finished, or 10 Jan.", s)

def nobody(s, p):
    """One day without a reply: the CRM team should call."""
    db.run("UPDATE stages SET alerted=? WHERE id=?", db.stamp(), s["id"])
    name = p["name"] if p else "the project manager"
    said = silent(p, name, s)
    flow.log(s["ws"], s["id"], "SiteYes", "no reply", said)
    events.track(s["ws"], "no_reply")
    mail.queue(s, "NO REPLY", note=f"{said}. Please call{' ' + p['phone'] if p and p['phone'] else ''}")

from . import agent, daily, flats, form   # last, because they use this module
