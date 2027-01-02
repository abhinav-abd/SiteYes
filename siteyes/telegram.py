"""Telegram in and out. Long polling, so no public address is needed."""
import os, re, secrets, time
import requests
from . import calls, daily, db, events, excel, flats, flow, form, rules, talk

held = {}   # chat id -> message that arrived before we knew which stage it was about
picks = {}  # chat id -> (when we asked "Which stage is this about?", the choices we gave)
OPEN_PICK = 15 * 60     # seconds that question stays open
HEARD, RIGHT = "I heard:\n", "\n\nIs this right?"
answered = set()    # voice notes already confirmed, so a double tap counts once

def api(method, files=None, **data):
    base, token = os.environ.get("TELEGRAM_API", "https://api.telegram.org"), os.environ.get("BOT_TOKEN", "")
    try:
        r = requests.post(f"{base}/bot{token}/{method}", timeout=40, **({"data": data, "files": files} if files else {"json": data}))
        out = r.json()
        if not out.get("ok"): print("Telegram error:", method, out.get("description"), flush=True)
        return out.get("result") if out.get("ok") else None
    except (requests.RequestException, ValueError) as e:
        print("Telegram unreachable:", method, type(e).__name__, flush=True)   # the full error holds the token
        return None

def learn_name():
    """The bot's own name, for invite links. Asks Telegram only while we do not know it."""
    if not os.environ.get("BOT_USERNAME") and (bot := api("getMe")): os.environ["BOT_USERNAME"] = bot["username"]

def keys(buttons):
    size = 4 if any(d.startswith("u-") for _, d in buttons) else 2 if len(buttons) > 3 else 3
    return [[{"text": t, "callback_data": d} for t, d in buttons[k:k + size]] for k in range(0, len(buttons), size)]

def send(p, text, buttons=(), photos=(), file=None):
    data = {"chat_id": p["chat_id"], "text": text}
    if buttons: data["reply_markup"] = {"inline_keyboard": keys(buttons)}
    sent = api("sendMessage", **data)
    return sent and sent.get("message_id")

def fetch(file_id):
    info = api("getFile", file_id=file_id)
    if not info: return None
    base, token = os.environ.get("TELEGRAM_API", "https://api.telegram.org"), os.environ.get("BOT_TOKEN", "")
    try:
        r = requests.get(f"{base}/file/bot{token}/{info['file_path']}", timeout=60)
        r.raise_for_status()
        return r.content
    except requests.RequestException as e:
        print("Download failed:", type(e).__name__, flush=True)
        return None

def save(file_id, ext="jpg"):
    """Keep our own copy. The name is random, so it cannot be guessed."""
    data = fetch(file_id)
    if data is None: return None
    name = f"{secrets.token_urlsafe(18)}.{ext}"
    (db.folder() / "photos" / name).write_bytes(data)
    return name

def heard(m):
    """The words in a voice note. Raises Refused with something to tell the person."""
    v = m.get("voice") or m["audio"]
    if v.get("file_size", 0) > 19_000_000: raise flow.Refused("That recording is too long. Please send the important part, or type it.")
    if not calls.can_hear(): raise flow.Refused("I cannot listen to voice notes yet. Please type it.")
    data = fetch(v["file_id"])
    if not data: raise flow.Refused("I could not open that recording. Please send it again.")
    return calls.transcribe(data, v.get("file_name") or "voice.ogg")

def repeat(people, m):
    """Says a voice note back before anything is done with it. One wrong word can turn a delay into a finished floor."""
    chat = m["chat"]["id"]
    try: text = heard(m)[:3000]
    except flow.Refused as no: return api("sendMessage", chat_id=chat, text=str(no))
    events.track(people[0]["ws"], "voice_heard")
    quoted = m.get("reply_to_message", {}).get("message_id") or ""       # the message he was answering
    api("sendMessage", chat_id=chat, text=HEARD + text + RIGHT, reply_markup={"inline_keyboard": [[{"text": "Yes", "callback_data": f"heard:{quoted}"}, {"text": "No", "callback_data": "misheard:"}]]})

def confirmed(chat, what, quoted, message):
    """He tapped Yes or No. The words come from the message itself, so this works after a restart too."""
    mid, text, people = message.get("message_id"), message.get("text") or "", me(chat)
    if not people or (chat, mid) in answered: return None
    answered.add((chat, mid))
    if not (text.startswith(HEARD) and text.endswith(RIGHT)): return api("sendMessage", chat_id=chat, text="That message is too old. Please say it again, or type it.")
    words = text[len(HEARD):-len(RIGHT)]
    events.track(people[0]["ws"], "voice_confirmed" if what == "heard" else "voice_rejected")
    api("editMessageText", chat_id=chat, message_id=mid, text=f"You said:\n{words}" if what == "heard" else "Not used. Please type it, or send the voice note again.")
    if what == "heard": return on_message({"chat": {"id": chat, "type": "private"}, "text": words, "spoken": True, **({"reply_to_message": {"message_id": int(quoted)}} if quoted.isdigit() else {})})

def me(chat):
    """Everyone on this phone. One phone can be two project managers, so whoever we talked to last comes first."""
    return db.rows("SELECT * FROM people WHERE chat_id=? ORDER BY (SELECT MAX(id) FROM messages WHERE person_id=people.id) DESC, id", chat)

def stages(people, role, where):
    """(person, stage) pairs this chat may answer about, soonest first."""
    found = []
    for p in people:
        if p["role"] != role: continue
        for s in db.rows(f"SELECT * FROM stages WHERE ws=? AND {where} ORDER BY plan", p["ws"]):
            if role != "manager" or p["id"] in [x["id"] for x in flow.people(p["ws"], role, s["tower"])]: found.append((p, s))
    return found

def start(chat, code):
    p = code and db.row("SELECT * FROM people WHERE (code=? AND role='manager') OR tgcode=?", code, code)
    if not p and (known := me(chat)):
        found = [x for q in known if q["role"] == "manager" for x in daily.waiting(q)]
        return api("sendMessage", chat_id=chat, text="You are already connected. An invite link works only once." + (f" {len(found)} question{'s' if len(found) > 1 else ''} still wait{'' if len(found) > 1 else 's'} for you:\n{daily.names(found)}" if found else " Nothing is waiting for you now."))
    if not p: return api("sendMessage", chat_id=chat, text="Please ask your CRM team for your own SiteYes invite link.")
    column = "tgcode" if p["tgcode"] == code else "code"
    changed, _ = db.run(f"UPDATE people SET chat_id=?, {column}=NULL WHERE id=? AND {column}=?", chat, p["id"], code)
    if not changed: return None
    p = db.row("SELECT * FROM people WHERE id=?", p["id"])
    work = db.row("SELECT name FROM workspaces WHERE id=?", p["ws"])["name"]
    if p["role"] != "manager": return talk.tell(p, f"Hi {p['name']}. You will get {work} alerts here. When I ask you to call the project manager, reply with a voice note or a short text and I will log the call." + ("\nThis phone is also the project manager, so I will ask you about the stages here too." if talk.both(p) else ""))
    talk.tell(p, f"Hi {p['name']}. You are the contact for {work} on SiteYes. I will ask you here when a stage is due. You can also tell me about a delay at any time, like: 1 week delay.{' You can type or send a voice note in Hindi, Marathi or English.' if calls.can_hear() else ''}\nNot you? Tell your CRM team.")
    found = daily.waiting(p)
    if found: daily.ask(p, found)

def plan(people, m):
    """The project manager sends his plan as an Excel file. Same rules as the website's upload, and the CRM team can undo it there."""
    mine = [p for p in people if p["role"] == "manager"]
    p, doc = mine[0], m["document"]
    if len({x["ws"] for x in mine}) > 1: return talk.tell(p, "You are on more than one project, so please give this file to your CRM team.")
    if doc.get("file_size", 0) > 5_000_000: return talk.tell(p, "This file is over 5 MB. Keep only the plan sheet and send it again.")
    data = fetch(doc["file_id"])
    if not data: return talk.tell(p, "I could not open that file. Please send it again.")
    try: out = excel.load(p["ws"], doc["file_name"], data)
    except flow.Refused as no: return talk.tell(p, str(no))
    did = " and ".join(x for x in (f"{out['added']} stage{'s' if out['added'] != 1 else ''} added" if out["added"] else "", f"{out['moved']} date{'s' if out['moved'] != 1 else ''} updated" if out["moved"] else "") if x) or "nothing new"
    talk.tell(p, f"Got your plan: {did}." + ("\nPlease check:\n" + "\n".join(out["skipped"][:8]) + (f"\nand {len(out['skipped']) - 8} more" if len(out["skipped"]) > 8 else "") if out["skipped"] else ""))
    if out["added"] or out["moved"]:
        for c in flow.people(p["ws"], "crm"):
            if c["chat_id"]: talk.tell(c, f"{p['name']} sent a new plan: {did}. Please check the dates and amounts in SiteYes.")

def pick(chat, m, options, word):
    first = not choosing(chat) or not (m.get("photo") or m.get("document"))       # an album gets one question, but every message gets an answer
    held.setdefault(chat, []).append(m)
    both = []       # one call often covers every stage of one project manager
    if options[0][0]["role"] == "crm":
        for _, s in options:
            n, who = len(calls.also(s)) + 1, talk.contact(s)
            if n > 1 and who["id"] not in [x[0] for x in both]: both.append((who["id"], f"All {n} stages with {who['name']}", s["id"]))
    picks[chat] = (time.time(), options)
    many = len({s["ws"] for _, s in options}) > 1       # two projects can have a tower with the same name
    label = lambda s: f"{db.row('SELECT name FROM workspaces WHERE id=?', s['ws'])['name']}: {flow.title(s)}" if many else flow.title(s)
    if first: api("sendMessage", chat_id=chat, text=word, reply_markup={"inline_keyboard": [[{"text": t, "callback_data": f"pickall:{sid}"}] for _, t, sid in both[:3]] + [[{"text": label(s), "callback_data": f"pick:{s['id']}"}] for _, s in options[:8]] + [[{"text": "None of these", "callback_data": "none:"}]]})

def named_in(options, text):
    """He names a stage in these words."""
    return bool(text) and bool(talk.addressed(options, text) or talk.named(options, text))

def meant(people, text):
    """The stages he means when he names a tower. A name always wins over what we were talking about."""
    found = text and talk.addressed(stages(people, "manager", "status IN ('manager','planned','draft','blocked','crm','raised')"), text)
    if not found or len(found) == 1: return found or None
    asked = [x for x in found if x[0]["stage_id"] == x[1]["id"] and x[0]["step"] in daily.OPEN]
    if len(asked) == 1: return asked
    waiting, ahead = ([x for x in found if x[1]["status"] in some] for some in (("manager",), ("planned", "draft", "blocked")))
    return waiting or ahead or found

def give(chat, p, s, m, text):
    """Put this message on this stage, whatever else is open."""
    old = (flow.last_delay(s["id"]) or {}) if s["status"] in ("planned", "blocked") else {}
    db.run("UPDATE people SET step=CASE WHEN stage_id=? AND step IS NOT NULL THEN step ELSE ? END, stage_id=? WHERE id=?", s["id"], "more" if old else None, s["id"], p["id"])
    p = db.row("SELECT * FROM people WHERE id=?", p["id"])
    if not m.get("photo") and not m.get("document") and form.typed(p, text): return None
    out = take(db.row("SELECT * FROM people WHERE id=?", p["id"]), db.row("SELECT * FROM stages WHERE id=?", s["id"]), m, text)
    return out if isinstance(out, tuple) else None

def choosing(chat):
    """The choices of a "Which stage is this about?" that he has not answered yet."""
    if chat in picks and (chat not in held or picks[chat][0] < time.time() - OPEN_PICK): unused(chat)
    return picks[chat][1] if chat in picks else None

def what_waits(kept):
    """“painting done” and 4 photos: what he sent before we knew the stage."""
    n, said = sum(bool(m.get("photo")) for m in kept), " / ".join(t for m in kept if (t := (m.get("text") or m.get("caption") or "").strip()))
    files = sum(bool(m.get("document")) for m in kept)
    return " and ".join(x for x in (f"“{said[:150]}”" if said else "", f"{n} photo{'s' if n > 1 else ''}" if n else "", f"{files} file{'s' if files > 1 else ''}" if files else "") if x)

def unused(chat):
    """He went on with something else, so what he sent before is not put on any stage. He is told, so nothing is lost quietly."""
    kept = held.pop(chat, []) if chat in picks else []
    picks.pop(chat, None)
    if kept and any(m.get("photo") or m.get("document") or not re.fullmatch(form.NOTHING, (m.get("text") or "").lower()) for m in kept): api("sendMessage", chat_id=chat, text=f"I did not use {what_waits(kept)}, because I do not know which stage it is for. If it still counts, send it again with the tower and floor.")

def on_message(m):
    """Returns (person, stage id, text) when a project manager's reply needs settling."""
    chat = m["chat"]["id"]
    if m["chat"].get("type") != "private": return None
    text = (m.get("text") or m.get("caption") or "").strip()
    if text.startswith("/start") and not m.get("spoken"): return start(chat, text[6:].strip())
    people = me(chat)
    talking = next((p for p in people if p["role"] == "manager"), None)      # what he types answers the question he was asked last
    if not people: return api("sendMessage", chat_id=chat, text="Please ask your CRM team for your own SiteYes invite link.")
    to_call = stages(people, "crm", "status='manager' AND alerted IS NOT NULL")
    if (m.get("voice") or m.get("audio")) and (to_call or m.get("reply_to_message") or any(p["role"] == "manager" for p in people)): return repeat(people, m)       # it comes back as words when he taps Yes
    target = None if m.get("reply_to_message") else meant(people, text)
    if (options := choosing(chat)) and options[0][0]["role"] == "manager" and not m.get("reply_to_message"):       # "Which stage is this about?" is still open, so nothing goes to a stage yet
        found = target or (talk.named(options, text) if text else None)
        mine, media = stages(people, "manager", "1=1"), m.get("photo") or m.get("document")
        before = found is not None and any(named_in(mine, x.get("text") or x.get("caption") or "") for x in held[chat])
        if found is not None and (before or len(found) != 1): unused(chat)        # what he sent was about another stage, or he names one that is not in the list
        elif found:       # he typed the answer. "Tower A" is only that, and "Tower A finished" says more
            if media: held[chat].append(m)
            elif not talk.only_name(found[0][1], text):       # a whole new sentence, so his earlier words do not count for this stage
                old = [x for x in held[chat] if not x.get("photo") and not x.get("document")]
                held[chat] = [x for x in held[chat] if x not in old] + [m]
                if any(rules.read(x.get("text") or "")[0] not in (None, rules.read(text)[0]) for x in old): api("sendMessage", chat_id=chat, text=f"I did not use {what_waits(old)}. If it still counts, send it again with the tower and floor.")
            return picked(chat, *found[0])
        else:
            if not media and (kind := rules.read(text)[0]) and any(rules.read(x.get("text") or "")[0] not in (None, kind) for x in held[chat]): unused(chat)       # other news, so the two never end up on one stage
            return pick(chat, m, options, "Which stage is this about?")
    wrong = bool(re.search(rules.WRONG, rules.clean(text))) and not m.get("photo") and not m.get("document")
    if wrong:       # he says a call note is not what he said
        notes = [(p, s) for p in people if p["role"] == "manager" and (s := talk.disputed(p, text))]
        if target and len(target) == 1 and talk.noted(*target[0]): notes = target
        elif target: notes = []
        if len(notes) == 1: return talk.dispute(*notes[0], text) and None
        if notes: return pick(chat, m, notes, "Which stage is this about?")
    if target and len(target) == 1 and target[0][1]["status"] not in ("crm", "raised"): return give(chat, *target[0], m, text)
    if target and len(target) > 1: return pick(chat, m, target, "Which stage is this about?")
    if target and (m.get("photo") or m.get("document")): return take(*target[0], m, text)
    managers = [p for p in people if p["role"] == "manager"]
    done = target[0] if target else finished_lately(people, text)
    if not m.get("photo") and not m.get("document"):
        others = stages(people, "manager", "status IN ('manager','planned','draft','blocked')")
        if wrong and not target and talk.named(others, text) is None and not (len(managers) == 1 and talking["step"] in form.STEPS):      # which of the finished ones does he take back?
            over = [x for x in stages(people, "manager", "status IN ('crm','raised')") if db.row("SELECT 1 FROM messages WHERE person_id=? AND stage_id=? AND mine=1 AND at>=?", x[0]["id"], x[1]["id"], talk.ago(3 * 24 * 60))]
            if over and len(ask := over + [x for x in others if x[1]["status"] == "manager"]) > 1: return pick(chat, m, ask, "Which stage is this about?")
        named = bool(target) or done and talk.named([done], text) and not talk.named(others, text)        # "7th floor pura nahi hua" is about the 7th, whatever we talked about last
        if done and (named or not any(s["status"] == "manager" for _, s in others)) and (named or not any(p["step"] in form.STEPS[:4] for p in people)):
            (kind, when), low = rules.read(text), rules.clean(text)
            if re.search(rules.WRONG, low) or kind in ("later", "blocked") and re.search(rules.NOT + "|" + rules.PART, low): return talk.take_back(*done, text) and None
            if kind == "blocked" or kind == "later" and (when or re.search(rules.LATE, low)):        # it may be about other work, so ask before a finished stage is opened again
                if not target and (ahead := [x for x in stages(people, "manager", "status IN ('planned','draft','blocked')") if talk.named([x], text) != []]): return pick(chat, m, [done, *ahead], "Which stage is this about?")
                held[chat] = [m]
                talk.tell(done[0], f"{flow.title(done[1])} is marked as finished. Is it not finished after all?", done[1], talk.press(done[1], (("Not finished", "pick"), ("It is finished", "drop"))))
                return None
            if target: return talk.tell(done[0], f"{flow.title(done[1])} is already marked as finished. If that is wrong, type: {flow.title(done[1])} not finished.", done[1]) and None
        if talking and talking["step"] in ("confirm", "more") and len(managers) > 1 and not m.get("reply_to_message"):      # his delay is settled, and someone else on this phone still has an open question
            if theirs := [(p, s) for p, s in others if p["id"] != talking["id"] and (s["status"] == "manager" or p["stage_id"] == s["id"] and p["step"] in daily.OPEN)]:
                return pick(chat, m, theirs + [x for x in others if x[0]["id"] == talking["id"] and x[1]["id"] == talking["stage_id"]], "Which stage is this about?")
    if (other := elsewhere(people, m, text)) is not None: return other or None
    if talking and not quoted_other(people, talking, m) and not m.get("photo") and not m.get("document") and form.typed(talking, text): return None
    if re.search(r"\.(xlsx|csv|xls)$", (m.get("document") or {}).get("file_name") or "", re.I) and any(p["role"] == "manager" for p in people): return plan(people, m)
    quoted = m.get("reply_to_message", {}).get("message_id")
    asked = quoted and db.row("SELECT * FROM messages WHERE tg_id=? AND person_id IN (%s)" % ",".join(str(p["id"]) for p in people), quoted)
    # an answer to one of our messages belongs to the person and stage that message was for
    if asked and (p := next(x for x in people if x["id"] == asked["person_id"])) and asked["stage_id"]:
        s = db.row("SELECT * FROM stages WHERE id=?", asked["stage_id"])
        if s: return note(p, s, m, text) if p["role"] != "manager" else take(p, s, m, text)
    waiting = stages(people, "manager", "status='manager'")
    if to_call and not waiting:
        return note(*to_call[0], m, text) if len(to_call) == 1 else pick(chat, m, to_call, "Which call is this about?")
    if not any(p["role"] == "manager" for p in people): return api("sendMessage", chat_id=chat, text="Nothing is waiting for you. I will message you when there is news.")
    if not waiting:
        # a certificate that comes after the stage was marked ready
        if (m.get("document") or m.get("photo")) and (owed := [x for x in stages(people, "manager", "status IN ('crm','raised') AND cert_file IS NULL") if flow.cert_rule(x[1]["ws"]) != "none"]):
            if len(owed) == 1 or (owed := [x for x in owed if x[0]["step"] == "cert" and x[0]["stage_id"] == x[1]["id"]] or owed) and len(owed) == 1: return take(*owed[0], m, text)
            return pick(chat, m, owed, "Which stage is this certificate for?")
        ahead = stages(people, "manager", "status IN ('planned','draft','blocked')")
        if m.get("photo") and (got := finished_lately(people, "")):
            if thanked.get(chat, 0) < time.time() - 60: talk.tell(got[0], f"Thank you. I already have the photos for {flow.title(got[1])}.", got[1])
            thanked[chat] = time.time()
            return None
        news = m.get("photo") or m.get("document") or m.get("spoken") or rules.read(text)[0]
        if not ahead or not news: return api("sendMessage", chat_id=chat, text="Nothing is waiting for you. To report a delay early, type it here, like: 1 week delay.")
        same = chat not in held and talk.talking(ahead, text)       # still the same conversation, so do not ask
        return take(*same, m, text) if same else pick(chat, m, ahead, "Which stage is this about?")
    chosen = waiting if len(waiting) == 1 else current(people, waiting, m)
    if len(chosen) != 1: return pick(chat, m, chosen or waiting, "Which stage is this about?")
    return take(*chosen[0], m, text)

def current(people, waiting, m):
    """The stages this message can be about. One: the stage he is already writing about, or the one his daily list is at.
    When the last message was a new question, and others are still open, it can be any of them."""
    ids = ",".join(str(p["id"]) for p in people if p["role"] == "manager")
    last, wrote = (db.row(f"SELECT * FROM messages WHERE person_id IN ({ids}) {only} ORDER BY id DESC LIMIT 1") for only in ("", "AND mine=1"))
    here = next((x for x in waiting if last and (x[0]["id"], x[1]["id"]) == (last["person_id"], last["stage_id"])), None)
    if not here: return []
    same = wrote and wrote["stage_id"] == here[1]["id"] or (daily.run(here[0]).get("ids") or [0])[0] == here[1]["id"]
    found = [here] if same else [here] + [x for x in waiting if x[1]["id"] != here[1]["id"]]
    if not m.get("photo") and not m.get("document"): return found
    # a picture or a file: only a stage that waits for one. Someone else's floor on this phone may wait for the same thing
    needs = lambda s: s["done_on"] and (not s["cert_file"] if m.get("document") else len(flow.photos(s)) < flow.PHOTOS_NEEDED)
    if needs(here[1]) and not m.get("document") and flow.photos(here[1]): return [here]       # the rest of his photos
    able = [x for x in waiting if needs(x[1]) and (x in found or x[0]["id"] != here[0]["id"])]
    full = here[1]["cert_file"] if m.get("document") else here[1]["done_on"] and len(flow.photos(here[1])) >= flow.PHOTOS_NEEDED and flow.cert_ok(here[1])
    if (len(found) > 1 or full) and len(able) == 1 and not rules.read(m.get("caption") or "")[0]: return able
    return found + [x for x in able if x not in found]

def picked(chat, p, s):
    """He said which stage it is. Everything he sent since the question goes there."""
    picks.pop(chat, None)
    kept, done = held.pop(chat, []), []
    db.run("UPDATE people SET stage_id=?, step=CASE WHEN stage_id=? THEN step END WHERE id=?", s["id"], s["id"], p["id"])       # an open question about another stage is not answered by this
    for m in kept:
        p, now = db.row("SELECT * FROM people WHERE id=?", p["id"]), db.row("SELECT * FROM stages WHERE id=?", s["id"])
        words = (m.get("text") or m.get("caption") or "").strip()
        if not m.get("photo") and not m.get("document"):
            if re.search(rules.WRONG, rules.clean(words)) and talk.noted(p, now): talk.dispute(p, now, words); continue
            if now["status"] in ("crm", "raised"): talk.take_back(p, now, words); continue
        done.append(give(chat, p, now, m, words))
    return [d for d in done if isinstance(d, tuple)]

def finished_lately(people, text):
    """(person, stage) he finished: the one he names, or the last one he wrote about in the past 3 days. He may take it back."""
    over = stages(people, "manager", "status IN ('crm','raised')")
    if text and len(found := talk.named(over, text) or []) == 1: return found[0]
    for p in people:
        last = p["role"] == "manager" and db.row("SELECT stage_id, at FROM messages WHERE person_id=? AND stage_id IS NOT NULL ORDER BY id DESC LIMIT 1", p["id"])
        s = last and last["at"] >= talk.ago(3 * 24 * 60) and db.row("SELECT * FROM stages WHERE id=? AND status IN ('crm','raised')", last["stage_id"])
        if s and (talk.named([(p, s)], text) is None or talk.named([(p, s)], text)): return p, s

def quoted_other(people, talking, m):
    """He answers an older message that was for someone else on this phone."""
    q = m.get("reply_to_message", {}).get("message_id")
    return bool(q and db.row("SELECT 1 FROM messages WHERE tg_id=? AND person_id<>? AND person_id IN (%s)" % ",".join(str(p["id"]) for p in people), q, talking["id"]))

thanked = {}        # chat id -> when we last said the photos are in, so an album gets one answer

def elsewhere(people, m, text):
    """He names a stage that is not the one we are talking about. One wrong floor can raise a wrong demand, so never guess.
    Returns None when this does not apply, and otherwise what on_message should return."""
    if not text or m.get("reply_to_message") or not any(p["role"] == "manager" for p in people): return None
    mine = stages(people, "manager", "status IN ('manager','planned','draft','blocked')")
    found = talk.named(mine, text)
    kind, when = rules.read(text)
    if found is None or not (m.get("photo") or m.get("document") or kind and (found or when or kind == "finished")): return None        # "labour shifted to 3rd floor" is only a detail
    waiting = [x for x in mine if x[1]["status"] == "manager"]
    now = [x for x in mine if x[0]["stage_id"] == x[1]["id"] and (x[0]["step"] or x[1]["status"] == "manager")] or (waiting if len(waiting) == 1 else [])
    if any(s["id"] == n["id"] for _, s in found for _, n in now):
        who, s = found[0]
        if len(found) > 1 or who["id"] == next(p["id"] for p in people if p["role"] == "manager"): return None
        return () if not m.get("photo") and not m.get("document") and form.typed(who, text) else take(who, s, m, text) or ()        # the other manager on this phone, and he named his stage
    if len(found) == 1 and (not now or talk.exact(found[0][1], text)):
        db.run("UPDATE people SET stage_id=?, step=NULL WHERE id=?", found[0][1]["id"], found[0][0]["id"])
        return take(db.row("SELECT * FROM people WHERE id=?", found[0][0]["id"]), found[0][1], m, text) or ()
    options = found + [x for x in now if x not in found] or waiting
    if not options: return None
    for p, _ in now:
        if p["step"] in ("confirm", "more"): talk.step(p, None)      # that conversation was finished
    pick(m["chat"]["id"], m, options, "Which stage is this about?")
    return ()

def note(p, s, m, text):
    """Someone from the CRM team tells us about their call."""
    try:
        old = s["plan"]
        s, summary = calls.log(s, p["name"], text, bool(m.get("spoken")))
        new = {"planned": f" New date {db.nice(s['plan'])}, was {db.nice(old)}." if s["plan"] != old else "", "blocked": " Marked as blocked.", "manager": "" if talk.unsent(s, talk.contact(s)) else f" I will wait for a reply until {db.nice(s['due'])}."}.get(s["status"], "")
        talk.tell(p, f"Logged the call about {flow.title(s)}:\n{summary}\n{new.strip()}".rstrip(), s, talk.press(s, (("Undo", "unlog"),)))
    except flow.Refused as no: talk.tell(p, str(no), s)

def take(p, s, m, text):
    doc, photo, kind = m.get("document"), m.get("photo"), ((m.get("document") or {}).get("mime_type") or "")
    photos, file = [], None
    cert = re.search(r"cert|praman|प्रमाण", text, re.I) or (p["step"] == "cert" and p["stage_id"] == s["id"] and not s["cert_file"] and not m.get("media_group_id"))       # we just asked for it
    if (photo or kind.startswith("image/")) and not cert:       # a picture is a site photo, unless we asked for the certificate or its caption says so
        fid = photo[-1]["file_id"] if photo else doc["file_id"]
        saved = save(fid)
        if not saved: return talk.tell(p, "I could not save that photo. Please send it again.", s)
        photos = [(fid, saved)]
    elif photo or doc:
        ext = "jpg" if photo else {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png"}.get(kind)
        if not ext: return talk.tell(p, "Please send the certificate as a PDF or a picture.", s)
        fid = photo[-1]["file_id"] if photo else doc["file_id"]
        saved = save(fid, ext)
        if not saved: return talk.tell(p, "I could not save that file. Please send it again.", s)
        file = f"{'photo' if photo else 'doc'}:{fid}:{saved}"
    elif not text: return talk.tell(p, "Please send photos, the certificate or a short reply.", s)
    if file and s["status"] in ("crm", "raised") and not s["cert_file"]:
        db.run("UPDATE stages SET cert_file=?, cert_no=COALESCE(?,cert_no) WHERE id=?", file, rules.number(text), s["id"])
        flow.log(s["ws"], s["id"], p["name"], "certificate", "The architect's certificate came later")
        talk.said(p, s, text or "Certificate")
        if p["step"] == "cert": talk.step(p, None)
        talk.alert(s, f"The architect's certificate for {flow.title(s)} is in SiteYes.")
        return talk.tell(p, "Thank you. The certificate is saved.", s)
    if s["status"] not in ("planned", "draft", "blocked", "manager"): return talk.tell(p, "Thank you, but this stage has already moved on.", s)
    talk.reply(p, s, text, photos, file)
    return p, s["id"], text

def on_button(cb):
    api("answerCallbackQuery", callback_query_id=cb["id"])
    chat = cb["message"]["chat"]["id"]
    what, _, sid = cb.get("data", "").partition(":")
    if what in ("heard", "misheard"): return confirmed(chat, what, sid, cb["message"])
    if what == "go":
        p = next((p for p in me(chat) if p["role"] == "manager" and str(p["id"]) == sid), None)
        return daily.begin(p) if p else api("sendMessage", chat_id=chat, text="That request is not open for you.")
    s = sid.isdigit() and db.row("SELECT * FROM stages WHERE id=?", int(sid))
    mine = [p for p in me(chat) if s and p["ws"] == s["ws"]]
    p = next((p for p in mine if p["role"] == "manager" and p["id"] in [x["id"] for x in flow.people(s["ws"], "manager", s["tower"])]), None)
    crm = next((p for p in mine if p["role"] == "crm"), None)
    if what == "none":
        kept = held.pop(chat, []); picks.pop(chat, None)
        return api("sendMessage", chat_id=chat, text=f"OK, I did not use {what_waits(kept)}. Please send it again with the tower and floor, like: Tower A, 5th floor finished." if kept else "OK. Nothing was saved from that message.")
    if what not in ("pick", "pickall", "drop") and s and choosing(chat): unused(chat)
    if what == "drop" and p:
        held.pop(chat, None)
        return talk.tell(p, f"Good. {flow.title(s)} stays finished.", s)
    if what == "pick" and p and s["status"] in ("crm", "raised") and (kept := held.get(chat)) and not any(m.get("photo") or m.get("document") for m in kept):
        held.pop(chat)
        return talk.take_back(p, s, " / ".join(m.get("text") or "" for m in kept)) and None
    if what == "pick" and (p or crm):
        if chat not in held or chat in picks and s["id"] not in [x["id"] for _, x in picks[chat][1]]: return api("sendMessage", chat_id=chat, text="That question is closed. Please send your message again.")
        if p: return picked(chat, p, s)
        for m in held.pop(chat): note(crm, db.row("SELECT * FROM stages WHERE id=?", s["id"]), m, (m.get("text") or m.get("caption") or "").strip())
        picks.pop(chat, None)
        return None
    if what == "pickall" and crm:
        for m in held.pop(chat, []):
            try:
                done = calls.log_all([x for x in [s, *calls.also(s)] if x["status"] in calls.OPEN], crm["name"], (m.get("text") or m.get("caption") or "").strip(), bool(m.get("spoken")))
                talk.tell(crm, f"Logged the call about {len(done)} stages:\n{done[0][1]}\n\n{daily.names([x for x, _ in done])}\n\nTo change one, open it in SiteYes.")
            except flow.Refused as no: talk.tell(crm, str(no))
        return None
    if what == "unlog" and crm:
        try: s = calls.undo(s, crm["name"])
        except flow.Refused as no: return talk.tell(crm, str(no), s)
        return talk.tell(crm, f"Undone. {flow.title(s)} is back to {db.nice(s['plan'])}.", s)
    if not p: return api("sendMessage", chat_id=chat, text="That request is not open for you.")
    if what == "later": return daily.later(p, s["id"])
    talk.tap(p, s, what)
    if what.startswith(form.TAPS):       # show his ticks on the same message. An answered question loses its buttons
        now = flow.stage(s["ws"], s["id"])
        if what.startswith("u-") and now["status"] == "manager" and flats.open_(now) and what != "u-all":
            return api("editMessageReplyMarkup", chat_id=chat, message_id=cb["message"].get("message_id"), reply_markup={"inline_keyboard": keys(talk.press(now, flats.buttons(now)))}) if what != "u-done" else None
        left = what.startswith("c-") and now["status"] in ("planned", "blocked", "manager") and not (what == "c-done" and form.sofar(now).get("kind"))
        api("editMessageReplyMarkup", chat_id=chat, message_id=cb["message"].get("message_id"), reply_markup={"inline_keyboard": keys(talk.press(now, form.buttons(now, "cause"))) if left else []})

def handle(updates):
    """An album arrives as several updates, so read them all before choosing what to do."""
    todo = {}
    for u in updates:
        try:
            out = on_button(u["callback_query"]) if "callback_query" in u else on_message(u["message"]) if "message" in u else None
            for p, sid, text in (out if isinstance(out, list) else [out] if isinstance(out, tuple) else []):
                old = todo.get(sid, (p, ""))[1]
                todo[sid] = (p, f"{old} / {text}" if old and text else old or text)
        except Exception as e:
            print("Could not handle an update:", type(e).__name__, flush=True)
    for sid, (p, text) in todo.items():
        try:
            talk.settle(db.row("SELECT * FROM people WHERE id=?", p["id"]), sid, text)
        except flow.Refused as no:
            talk.tell(p, str(no))
        except Exception as e:
            print("Could not choose a next step:", type(e).__name__, flush=True)
    for chat in {(u.get("message") or (u.get("callback_query") or {}).get("message") or {}).get("chat", {}).get("id") for u in updates}:
        for p in db.rows("SELECT * FROM people WHERE chat_id=? AND run IS NOT NULL", chat) if chat else []:
            try: daily.go_on(p)
            except Exception as e: print("Could not go on:", type(e).__name__, flush=True)

def poll(stop=lambda: False):
    offset = 0
    while not stop():
        updates = api("getUpdates", offset=offset, timeout=25, allowed_updates=["message", "callback_query"])
        if updates is None:
            time.sleep(3)
            continue
        if any({"photo", "document"} & u.get("message", {}).keys() for u in updates):      # give the rest of an album a moment to arrive
            time.sleep(1.5)
            updates += [u for u in api("getUpdates", offset=updates[-1]["update_id"] + 1, timeout=0) or []]
        if updates:
            offset = updates[-1]["update_id"] + 1
            handle(updates)
