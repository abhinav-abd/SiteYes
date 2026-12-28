"""Telegram in and out. Long polling, so no public address is needed."""
import json, os, secrets, time
import requests
from . import db, flow, talk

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

def send(p, text, buttons=(), photos=(), file=None):
    chat = p["chat_id"]
    if photos: api("sendMediaGroup", chat_id=chat, media=[{"type": "photo", "media": x["file_id"]} for x in photos[:10]])
    if file:
        kind, fid = file.split(":")[:2]
        api("sendPhoto" if kind == "photo" else "sendDocument", chat_id=chat, **{"photo" if kind == "photo" else "document": fid})
    data = {"chat_id": chat, "text": text}
    if buttons: data["reply_markup"] = {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in buttons]]}
    sent = api("sendMessage", **data)
    return sent and sent.get("message_id")

def save(file_id, ext="jpg"):
    """Keep our own copy. The name is random, so it cannot be guessed."""
    info = api("getFile", file_id=file_id)
    if not info: return None
    base, token = os.environ.get("TELEGRAM_API", "https://api.telegram.org"), os.environ.get("BOT_TOKEN", "")
    try:
        r = requests.get(f"{base}/file/bot{token}/{info['file_path']}", timeout=60)
        r.raise_for_status()
    except requests.RequestException as e:
        print("Download failed:", type(e).__name__, flush=True)
        return None
    name = f"{secrets.token_urlsafe(18)}.{ext}"
    (db.folder() / "photos" / name).write_bytes(r.content)
    return name

def me(chat): return db.rows("SELECT * FROM people WHERE chat_id=?", chat)

def open_stages(people):
    """(person, stage) pairs waiting for this chat."""
    found = []
    for p in people:
        for s in db.rows("SELECT * FROM stages WHERE ws=? AND status=? ORDER BY due", p["ws"], p["role"]):
            if p["id"] in [x["id"] for x in flow.people(p["ws"], p["role"], s["tower"])]: found.append((p, s))
    return found

def start(chat, code, sender):
    p = code and db.row("SELECT * FROM people WHERE code=?", code)
    if not p: return api("sendMessage", chat_id=chat, text="Please ask your CRM team for your own SiteYes invite link.")
    changed, _ = db.run("UPDATE people SET chat_id=?, code=NULL WHERE id=? AND code=?", chat, p["id"], code)
    if not changed: return None
    p = db.row("SELECT * FROM people WHERE id=?", p["id"])
    work = db.row("SELECT name FROM workspaces WHERE id=?", p["ws"])["name"]
    does = {"engineer": "I will ask you here when a floor is due.", "architect": "I will send you finished stages to certify.", "vp": "I will send you certified stages to approve.",
            "manager": "I will tell you here when a stage is late or blocked."}.get(p["role"], "I will tell you here when a stage is ready.")
    talk.tell(p, f"Hi {p['name']}. You have joined {work} on SiteYes. {does}\nNot you? Tell your CRM team.")
    for q, s in open_stages([p]):
        if talk.handler(s)["id"] == p["id"]:
            db.run("UPDATE stages SET question=NULL WHERE id=? AND question LIKE 'Not delivered%'", s["id"])
            talk.announce(s)

def on_message(m):
    """Returns (person, stage id, text) when an engineer's reply needs settling."""
    chat = m["chat"]["id"]
    if m["chat"].get("type") != "private": return None
    text = (m.get("text") or m.get("caption") or "").strip()
    if text.startswith("/start"): return start(chat, text[6:].strip(), m.get("from", {}))
    people = me(chat)
    if not people: return api("sendMessage", chat_id=chat, text="Please ask your CRM team for your own SiteYes invite link.")
    waiting = open_stages(people)
    quoted = m.get("reply_to_message", {}).get("message_id")
    asked = quoted and db.row("SELECT * FROM messages WHERE tg_id=? AND person_id IN (%s)" % ",".join(str(p["id"]) for p in people), quoted)
    chosen = [x for x in waiting if asked and x[1]["id"] == asked["stage_id"]] or [x for x in waiting if x[0]["stage_id"] == x[1]["id"]]
    if not waiting: return api("sendMessage", chat_id=chat, text="Nothing is waiting for you. I will message you when a stage needs you.")
    if not chosen and len(waiting) > 1:
        first = chat not in held
        held.setdefault(chat, []).append(m)
        if first: api("sendMessage", chat_id=chat, text="Which stage is this about?", reply_markup={"inline_keyboard": [[{"text": flow.title(s), "callback_data": f"pick:{s['id']}"}] for _, s in waiting[:8]]})
        return None
    return take(*(chosen or waiting)[0], m, text)

def take(p, s, m, text):
    doc, photo = m.get("document"), m.get("photo")
    if p["role"] == "engineer":
        fid = photo[-1]["file_id"] if photo else doc["file_id"] if doc and (doc.get("mime_type") or "").startswith("image/") else None
        saved = fid and save(fid)
        if fid and not saved: return talk.tell(p, "I could not save that photo. Please send it again.", s)
        if not fid and not text: return talk.tell(p, "Please send photos or type a short reply.", s)
        # a picture sent as a file cannot go into an album later, so only keep real photos for sending on
        if doc and fid: return talk.tell(p, "Please send it as a photo, not as a file.", s)
        talk.reply(p, s, text, [(fid, saved)] if fid else [])
        return p, s["id"], text
    file = None
    if photo or doc:
        fid = photo[-1]["file_id"] if photo else doc["file_id"]
        ext = "jpg" if photo else {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png"}.get(doc.get("mime_type"))
        if not ext: return talk.tell(p, "Please send the certificate as a PDF or a photo.", s)
        saved = save(fid, ext)
        if not saved: return talk.tell(p, "I could not save that file. Please send it again.", s)
        file = f"{'photo' if photo else 'doc'}:{fid}:{saved}"
    talk.reply(p, s, text, file=file)

def on_button(cb):
    api("answerCallbackQuery", callback_query_id=cb["id"])
    chat = cb["message"]["chat"]["id"]
    what, _, sid = cb.get("data", "").partition(":")
    s = sid.isdigit() and db.row("SELECT * FROM stages WHERE id=?", int(sid))
    people = [p for p in me(chat) if s and p["ws"] == s["ws"]]
    p = next((p for p in people if p["role"] == s["status"]), people[0] if people else None)
    if not p: return api("sendMessage", chat_id=chat, text="That request is not open for you.")
    if what == "pick":
        db.run("UPDATE people SET stage_id=? WHERE id=?", s["id"], p["id"])
        p["stage_id"] = s["id"]
        done = [take(p, db.row("SELECT * FROM stages WHERE id=?", s["id"]), m, (m.get("text") or m.get("caption") or "").strip()) for m in held.pop(chat, [])]
        return [d for d in done if isinstance(d, tuple)]
    talk.tap(p, s, what)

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
        if any("photo" in u.get("message", {}) for u in updates):      # give the rest of an album a moment to arrive
            time.sleep(1.5)
            updates += [u for u in api("getUpdates", offset=updates[-1]["update_id"] + 1, timeout=0) or []]
        if updates:
            offset = updates[-1]["update_id"] + 1
            handle(updates)
