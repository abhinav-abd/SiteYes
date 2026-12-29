"""Telegram in and out. Long polling, so no public address is needed."""
import os, re, secrets, time
import requests
from . import calls, db, flow, form, rules, talk

held = {}   # chat id -> message that arrived before we knew which stage it was about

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
    size = 2 if len(buttons) > 3 else 3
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

def me(chat): return db.rows("SELECT * FROM people WHERE chat_id=?", chat)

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
    if not p: return api("sendMessage", chat_id=chat, text="Please ask your CRM team for your own SiteYes invite link.")
    column = "tgcode" if p["tgcode"] == code else "code"
    changed, _ = db.run(f"UPDATE people SET chat_id=?, {column}=NULL WHERE id=? AND {column}=?", chat, p["id"], code)
    if not changed: return None
    p = db.row("SELECT * FROM people WHERE id=?", p["id"])
    work = db.row("SELECT name FROM workspaces WHERE id=?", p["ws"])["name"]
    if p["role"] != "manager": return talk.tell(p, f"Hi {p['name']}. You will get {work} alerts here. When I ask you to call the project manager, reply with a voice note or a short text and I will log the call.")
    talk.tell(p, f"Hi {p['name']}. You are the contact for {work} on SiteYes. I will ask you here when a floor is due. You can also tell me about a delay at any time, like: 1 week delay.\nNot you? Tell your CRM team.")
    for q, s in stages([p], "manager", "status='manager'"):
        if talk.contact(s)["id"] == p["id"]:
            db.run("UPDATE stages SET question=NULL WHERE id=? AND question LIKE 'Not delivered%'", s["id"])
            talk.announce(s)

def pick(chat, m, options, word):
    first = chat not in held
    held.setdefault(chat, []).append(m)
    if first: api("sendMessage", chat_id=chat, text=word, reply_markup={"inline_keyboard": [[{"text": flow.title(s), "callback_data": f"pick:{s['id']}"}] for _, s in options[:8]]})

def on_message(m):
    """Returns (person, stage id, text) when a project manager's reply needs settling."""
    chat = m["chat"]["id"]
    if m["chat"].get("type") != "private": return None
    text = (m.get("text") or m.get("caption") or "").strip()
    if text.startswith("/start"): return start(chat, text[6:].strip())
    people = me(chat)
    if not people: return api("sendMessage", chat_id=chat, text="Please ask your CRM team for your own SiteYes invite link.")
    if (m.get("voice") or m.get("audio")) and calls.can_hear() and any(p["role"] == "manager" and p["step"] in form.STEPS for p in people):
        try: text = heard(m)[:1000]
        except flow.Refused as no: return api("sendMessage", chat_id=chat, text=str(no))
        m = {k: v for k, v in m.items() if k not in ("voice", "audio")} | {"text": text}       # heard once, so it is words from here on
    if any(form.typed(p, text) for p in people if p["role"] == "manager" and not m.get("photo") and not m.get("document")): return None
    quoted = m.get("reply_to_message", {}).get("message_id")
    asked = quoted and db.row("SELECT * FROM messages WHERE tg_id=? AND person_id IN (%s)" % ",".join(str(p["id"]) for p in people), quoted)
    to_call = stages(people, "crm", "status='manager' AND alerted IS NOT NULL")
    # an answer to one of our messages belongs to the person and stage that message was for
    if asked and (p := next(x for x in people if x["id"] == asked["person_id"])) and asked["stage_id"]:
        s = db.row("SELECT * FROM stages WHERE id=?", asked["stage_id"])
        if s: return note(p, s, m, text) if p["role"] != "manager" else take(p, s, m, text)
    waiting = stages(people, "manager", "status='manager'")
    if to_call and not waiting:
        return note(*to_call[0], m, text) if len(to_call) == 1 else pick(chat, m, to_call, "Which call is this about?")
    if not any(p["role"] == "manager" for p in people): return api("sendMessage", chat_id=chat, text="Nothing is waiting for you. I will message you when there is news.")
    if not waiting:
        ahead = stages(people, "manager", "status IN ('planned','draft','blocked')")
        news = m.get("photo") or m.get("document") or m.get("voice") or m.get("audio") or rules.read(text)[0]
        if not ahead or not news: return api("sendMessage", chat_id=chat, text="Nothing is waiting for you. To report a delay early, type it here, like: 1 week delay.")
        same = chat not in held and talk.talking(ahead, text)       # still the same conversation, so do not ask
        return take(*same, m, text) if same else pick(chat, m, ahead, "Which stage is this about?")
    chosen = [x for x in waiting if x[0]["stage_id"] == x[1]["id"]]
    if not chosen and len(waiting) > 1: return pick(chat, m, waiting, "Which stage is this about?")
    return take(*(chosen or waiting)[0], m, text)

def note(p, s, m, text):
    """Someone from the CRM team tells us about their call."""
    try:
        voice = bool(m.get("voice") or m.get("audio"))
        words = heard(m) if voice else text
        old = s["plan"]
        s, summary = calls.log(s, p["name"], words, voice)
        new = {"planned": f" New date {db.nice(s['plan'])}, was {db.nice(old)}." if s["plan"] != old else "", "blocked": " Marked as blocked."}.get(s["status"], " I will wait 1 more day for a reply.")
        talk.tell(p, f"Logged the call about {flow.title(s)}:\n{summary}\n{new.strip()}", s, talk.press(s, (("Undo", "unlog"),)))
    except flow.Refused as no: talk.tell(p, str(no), s)

def take(p, s, m, text):
    doc, photo, kind = m.get("document"), m.get("photo"), ((m.get("document") or {}).get("mime_type") or "")
    photos, file = [], None
    if m.get("voice") or m.get("audio"):
        try: text = heard(m)[:1000]
        except flow.Refused as no: return talk.tell(p, str(no), s)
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
    if s["status"] not in ("planned", "draft", "blocked", "manager"): return talk.tell(p, "Thank you, but this stage has already moved on.", s)
    talk.reply(p, s, text, photos, file)
    return p, s["id"], text

def on_button(cb):
    api("answerCallbackQuery", callback_query_id=cb["id"])
    chat = cb["message"]["chat"]["id"]
    what, _, sid = cb.get("data", "").partition(":")
    s = sid.isdigit() and db.row("SELECT * FROM stages WHERE id=?", int(sid))
    mine = [p for p in me(chat) if s and p["ws"] == s["ws"]]
    p = next((p for p in mine if p["role"] == "manager" and p["id"] in [x["id"] for x in flow.people(s["ws"], "manager", s["tower"])]), None)
    crm = next((p for p in mine if p["role"] == "crm"), None)
    if what == "pick" and (p or crm):
        kept, done = held.pop(chat, []), []
        if p: db.run("UPDATE people SET stage_id=? WHERE id=?", s["id"], p["id"])
        for m in kept:
            words, now = (m.get("text") or m.get("caption") or "").strip(), db.row("SELECT * FROM stages WHERE id=?", s["id"])
            if p: done.append(take(p, now, m, words))
            else: note(crm, now, m, words)
        return [d for d in done if isinstance(d, tuple)]
    if what == "unlog" and crm:
        try: s = calls.undo(s, crm["name"])
        except flow.Refused as no: return talk.tell(crm, str(no), s)
        return talk.tell(crm, f"Undone. {flow.title(s)} is back to {db.nice(s['plan'])}.", s)
    if not p: return api("sendMessage", chat_id=chat, text="That request is not open for you.")
    talk.tap(p, s, what)
    if what.startswith(form.TAPS):       # show his ticks on the same message. An answered question loses its buttons
        now = flow.stage(s["ws"], s["id"])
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
