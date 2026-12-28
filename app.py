"""Site milestone follow-up: ask site, engineer replies on Telegram, sales reviews, delays reach the manager."""
import os, re, sqlite3, secrets, threading, time, html
from datetime import datetime, date, timedelta, timezone
from pathlib import Path
import requests
from flask import Flask, request, redirect, abort, send_from_directory
import agent

BASE = Path(__file__).parent
if (BASE / ".env").exists():
    for line in (BASE / ".env").read_text(encoding="utf-8-sig").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"'))

TOKEN = os.environ.get("BOT_TOKEN", "")
BOT_USERNAME = os.environ.get("BOT_USERNAME", "Agentic_CRM_FollowUp_bot")
API = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
DB = os.environ.get("DB_PATH", str(BASE / "data.db"))
PHOTOS = BASE / "photos"
IST = timezone(timedelta(hours=5, minutes=30))
CSRF = secrets.token_hex(16)
CLOSED = "('accepted','phone')"

def now(): return datetime.now(IST).strftime("%Y-%m-%d %H:%M")
def today(): return datetime.now(IST).date()
def nice(d): return date.fromisoformat(d).strftime("%a, %d %b") if d else ""

def q(sql, args=(), one=False):
    con = sqlite3.connect(DB, timeout=10)
    con.row_factory = sqlite3.Row
    with con:
        cur = con.execute(sql, args)
        rows = cur.fetchall()
        last = cur.lastrowid
    con.close()
    if sql.lstrip().upper().startswith("SELECT"):
        return (rows[0] if rows else None) if one else rows
    return last

def init():
    PHOTOS.mkdir(exist_ok=True)
    q("""CREATE TABLE IF NOT EXISTS engineers(id INTEGER PRIMARY KEY, name TEXT, tower TEXT,
         code TEXT, chat_id INTEGER, tg_name TEXT, req_id INTEGER, step TEXT)""")
    q("""CREATE TABLE IF NOT EXISTS reqs(id INTEGER PRIMARY KEY, engineer_id INTEGER, tower TEXT,
         milestone TEXT, photo_must TEXT, flats INTEGER, amount TEXT, reply_by TEXT, status TEXT,
         kind TEXT, note TEXT, work_date TEXT, photo TEXT, asked_at TEXT, replied_at TEXT,
         photo_at TEXT, reviewed_at TEXT, reason TEXT, demand_at TEXT,
         first_reply_by TEXT, first_replied_at TEXT, first_called TEXT)""")
    for table, col in (("engineers", "role TEXT DEFAULT 'engineer'"), ("reqs", "reminded TEXT"), ("reqs", "alerted TEXT"),
                       ("reqs", "notyets INTEGER DEFAULT 0"), ("reqs", "question TEXT"), ("reqs", "phone_at TEXT")):
        try:
            q(f"ALTER TABLE {table} ADD COLUMN {col}")
        except sqlite3.OperationalError:
            pass

# ---------- Telegram ----------
def tg(method, **data):
    try:
        r = requests.post(f"{API}/bot{TOKEN}/{method}", json=data, timeout=40)
        out = r.json()
        if not out.get("ok"):
            print("Telegram error:", method, out.get("description"))
        return out.get("result")
    except (requests.RequestException, ValueError) as e:
        # never print the exception text: it contains the URL, which holds the token
        print("Telegram unreachable:", method, type(e).__name__)
        return None

def say(chat, text, buttons=None):
    data = {"chat_id": chat, "text": text}
    if buttons:
        data["reply_markup"] = {"inline_keyboard": [[{"text": t, "callback_data": d}] for t, d in buttons]}
    return tg("sendMessage", **data)

def buttons(rid):
    return [("✅ Done", f"done:{rid}"), ("⏳ Not yet", f"notyet:{rid}"), ("⛔ Blocked", f"blocked:{rid}")]

def send_request(rid, intro="Sales asks"):
    r = q("SELECT * FROM reqs WHERE id=?", (rid,), one=True)
    e = q("SELECT * FROM engineers WHERE id=?", (r["engineer_id"],), one=True)
    return say(e["chat_id"], f"{intro}\n\n{r['tower']} · {r['milestone']}\nIs this work finished?\n\n"
               f"Photo must show: {r['photo_must']}\nReply by {nice(r['reply_by'])}", buttons(rid))

def parse_date(text):
    text = re.sub(r"\s+", " ", text.strip())
    for fmt in ("%d %b %Y", "%d %B %Y", "%d/%m/%Y", "%d-%m-%Y", "%d %b", "%d %B", "%d/%m", "%d-%m"):
        try:
            if "%Y" in fmt:
                d = datetime.strptime(text, fmt).date()
            else:
                d = datetime.strptime(f"{text} {today().year}", fmt + " %Y").date()
                if d < today():
                    d = d.replace(year=d.year + 1)
        except ValueError:
            continue
        return d if d >= today() else None
    return None

def set_step(eid, rid, step):
    q("UPDATE engineers SET req_id=?, step=? WHERE id=?", (rid, step, eid))

def submit(e, r, kind, note, work_date=None, photo=None, photo_at=None):
    t = now()
    q("""UPDATE reqs SET status='review', kind=?, note=?, work_date=?, photo=?, photo_at=?, replied_at=?,
         question=NULL, first_replied_at=COALESCE(first_replied_at, ?) WHERE id=?""",
      (kind, note, work_date, photo, photo_at, t, t, r["id"]))
    set_step(e["id"], None, None)
    say(e["chat_id"], "Sent to Sales. Thank you.")
    if kind == "Not yet":
        q("UPDATE reqs SET notyets=notyets+1 WHERE id=?", (r["id"],))
        if r["notyets"] + 1 == 2:
            alert_manager(r["id"], "Second 'Not yet'")
    question = agent.follow_up(kind, r["tower"], r["milestone"], note)
    if question:  # the reply is already with Sales; this only asks for the missing detail
        q("UPDATE reqs SET question=? WHERE id=? AND status='review'", (question, r["id"]))
        set_step(e["id"], r["id"], "followup")
        say(e["chat_id"], question)

def alert_manager(rid, why):
    r = q("SELECT r.*, e.name FROM reqs r JOIN engineers e ON e.id=r.engineer_id WHERE r.id=?", (rid,), one=True)
    managers = q("SELECT * FROM engineers WHERE role='manager' AND chat_id IS NOT NULL")
    if not managers:
        return False
    facts = (f"{why}. {r['tower']}, {r['milestone']}. Engineer: {r['name']}. Asked {r['asked_at']}. "
             f"Reply-by date {nice(r['reply_by'])}. " + (f"Last reply: {r['kind']}: {r['note']}" if r["kind"] else "No reply yet."))
    text = f"{why}\n{r['tower']} · {r['milestone']}\nWaiting: {r['flats']} flats · {r['amount']}\n\n{agent.summary(facts)}"
    return any([say(m["chat_id"], text) for m in managers])

def tick():
    """Reminder on the reply-by date; manager alert the day after. Safe to run repeatedly."""
    day = today().isoformat()
    hour = int(os.environ.get("REMINDER_HOUR", "9"))
    for r in q("SELECT * FROM reqs WHERE status='asked'"):
        if r["reply_by"] == day and r["reminded"] != day and datetime.now(IST).hour >= hour:
            if send_request(r["id"], "Reminder: reply due today"):
                q("UPDATE reqs SET reminded=? WHERE id=?", (day, r["id"]))
        elif r["reply_by"] < day and r["alerted"] != r["reply_by"]:
            if alert_manager(r["id"], "No reply yet"):
                q("UPDATE reqs SET alerted=? WHERE id=?", (r["reply_by"], r["id"]))

def scheduler():
    while True:
        try:
            tick()
        except Exception as ex:
            print("Reminder check failed:", type(ex).__name__)
        time.sleep(60)

def save_photo(file_id, rid):
    info = tg("getFile", file_id=file_id)
    if not info:
        return None
    try:
        res = requests.get(f"{API}/file/bot{TOKEN}/{info['file_path']}", timeout=60)
        res.raise_for_status()
    except requests.RequestException as ex:
        print("Photo download failed:", type(ex).__name__)
        return None
    name = f"req{rid}_{int(time.time())}.jpg"
    (PHOTOS / name).write_bytes(res.content)
    return name

def on_button(cb):
    tg("answerCallbackQuery", callback_query_id=cb["id"])
    chat = cb["message"]["chat"]["id"]
    action, _, rid = cb.get("data", "").partition(":")
    r = q("SELECT * FROM reqs WHERE id=?", (rid,), one=True)
    e = r and q("SELECT * FROM engineers WHERE id=? AND chat_id=?", (r["engineer_id"], chat), one=True)
    if not e or r["status"] != "asked":
        return say(chat, "That request is no longer open.")
    prompts = {"done": ("photo", f"Send one photo showing: {r['photo_must']}"),
               "notyet": ("progress", "One line: how far is it?"),
               "blocked": ("reason", "One line: what is stopping the work?")}
    if action in prompts:
        step, text = prompts[action]
        set_step(e["id"], r["id"], step)
        say(chat, f"{r['tower']} · {r['milestone']}\n{text}")

def on_message(m):
    chat = m["chat"]["id"]
    if m["chat"].get("type") != "private":
        return
    text = (m.get("text") or "").strip()
    if text.startswith("/start"):
        code = text[6:].strip()
        e = code and q("SELECT * FROM engineers WHERE code=?", (code,), one=True)
        if not e:
            return say(chat, "Ask Sales for your personal invite link.")
        who = m.get("from", {})
        tg_name = who.get("username") or who.get("first_name", "unknown")
        q("UPDATE engineers SET chat_id=?, tg_name=?, code=NULL WHERE id=?", (chat, tg_name, e["id"]))
        if e["role"] == "manager":
            return say(chat, f"Hi {e['name']}. You will get an alert here when a site milestone is delayed.")
        return say(chat, f"Hi {e['name']}. You are added as site engineer for {e['tower']}.\n"
                         "I will ask you when a payment milestone needs confirming.\n"
                         "Not you, or wrong tower? Tell Sales.")
    e = q("SELECT * FROM engineers WHERE chat_id=? AND step IS NOT NULL", (chat,), one=True)
    if not e:
        return say(chat, "Tap a button on a request to reply.")
    r = q("SELECT * FROM reqs WHERE id=?", (e["req_id"],), one=True)
    if e["step"] == "followup":
        if not r or r["status"] != "review" or r["engineer_id"] != e["id"]:
            set_step(e["id"], None, None)
            return say(chat, "Sales has already looked at that reply.")
        if not text:
            return say(chat, "Please type your answer.")
        q("UPDATE reqs SET note=?, question=NULL WHERE id=?", (f"{r['note']} / Added: {text}", r["id"]))
        set_step(e["id"], None, None)
        return say(chat, "Added. Thank you.")
    if not r or r["status"] != "asked" or r["engineer_id"] != e["id"]:
        set_step(e["id"], None, None)
        return say(chat, "That request is no longer open.")
    step = e["step"]
    if step == "photo":
        if not m.get("photo"):
            return say(chat, "Done needs a photo. Please send it as a photo, not a file.")
        name = save_photo(m["photo"][-1]["file_id"], r["id"])
        if not name:
            return say(chat, "I could not save that photo. Please send it again.")
        q("UPDATE reqs SET photo=?, photo_at=? WHERE id=?", (name, now(), r["id"]))
        set_step(e["id"], r["id"], "note")
        return say(chat, "Add one line: which floor and which work is finished?")
    if not text:
        return say(chat, "Please type your answer.")
    if step == "note":
        submit(e, r, "Done", text, photo=r["photo"], photo_at=r["photo_at"])
    elif step == "progress":
        q("UPDATE reqs SET note=? WHERE id=?", (text, r["id"]))
        set_step(e["id"], r["id"], "date")
        say(chat, "When will it be finished? Type a date, like 2 Jan.")
    elif step == "date":
        d = parse_date(text)
        if not d:
            return say(chat, "Type a date from today onwards, like 2 Jan.")
        submit(e, r, "Not yet", r["note"], work_date=d.isoformat())
    elif step == "reason":
        submit(e, r, "Blocked", text)

def poll():
    offset = 0
    while True:
        updates = tg("getUpdates", offset=offset, timeout=25, allowed_updates=["message", "callback_query"])
        if updates is None:
            time.sleep(3)
            continue
        for u in updates:
            offset = u["update_id"] + 1
            try:
                if "callback_query" in u:
                    on_button(u["callback_query"])
                elif "message" in u:
                    on_message(u["message"])
            except Exception as ex:
                print("Could not handle an update:", type(ex).__name__, ex if "http" not in str(ex) else "")

# ---------- Sales web page (this computer only) ----------
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 100_000
esc = lambda v: html.escape(str(v if v is not None else ""))

@app.before_request
def guard():
    if request.host.split(":")[0] not in ("127.0.0.1", "localhost"):
        abort(403)
    if request.method == "POST" and request.form.get("csrf") != CSRF:
        abort(403)

CSS = """
:root{--ink:#14212e;--muted:#536273;--line:#d8e0e8;--blue:#1457a8;--red:#a3261d;--amber:#7a4600}
*{box-sizing:border-box}body{font:16px/1.45 system-ui,sans-serif;max-width:960px;margin:0 auto;padding:0 16px 32px;color:var(--ink)}
nav{display:flex;gap:4px;border-bottom:1px solid var(--line)}nav a{padding:12px;color:var(--muted);text-decoration:none}
nav a[aria-current]{color:var(--ink);box-shadow:inset 0 -2px var(--blue)}
h1{font-size:22px;margin:20px 0 12px}a{color:var(--blue)}small,.muted{color:var(--muted);font-size:14px}
.head{display:flex;justify-content:space-between;align-items:center;gap:12px}
button,.btn{font:inherit;min-height:44px;padding:9px 16px;border-radius:8px;border:1px solid var(--blue);background:var(--blue);color:#fff;cursor:pointer;text-decoration:none;display:inline-block}
.quiet{background:#fff;color:var(--ink);border-color:#9aa8b6}.danger{background:#fff;color:var(--red);border-color:var(--red)}
input,select{font:inherit;min-height:44px;padding:8px 10px;border:1px solid #7b8a99;border-radius:8px;width:100%;background:#fff}
input[type=radio]{width:auto;min-height:0;margin-right:6px}
form.fields{max-width:480px}label{display:block;margin:12px 0}fieldset{border:0;padding:0;margin:16px 0}legend{margin-bottom:6px}
fieldset label{display:inline-block;margin:0 24px 0 0;padding:8px 0}
ul.list{list-style:none;padding:0;margin:8px 0}ul.list li{display:grid;grid-template-columns:1fr 220px;gap:8px 16px;padding:14px 0;border-bottom:1px solid var(--line);align-items:start}
.actions{display:flex;flex-direction:column;align-items:flex-end;gap:8px}.actions form{display:flex;gap:8px}
summary{cursor:pointer;color:var(--blue);padding:10px 0}
.late{color:var(--red);font-weight:600}.wait{color:var(--amber);font-weight:600}
img{max-width:100%;max-height:420px;border-radius:8px}code{overflow-wrap:anywhere}
.error{color:var(--red)}
@media(max-width:600px){ul.list li{grid-template-columns:1fr}.actions{align-items:flex-start}}
"""

def page(body):
    here = request.path
    nav = "".join(f'<a href="{u}"{" aria-current=page" if here == u else ""}>{t}</a>'
                  for u, t in (("/", "Requests"), ("/ask", "Ask site"), ("/engineers", "People")))
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>Milestone follow-up</title><style>{CSS}</style><nav>{nav}</nav><main>{body}</main>")

def form(action, inner, cls=""):
    return f'<form class="{cls}" method="post" action="{action}"><input type="hidden" name="csrf" value="{CSRF}">{inner}</form>'

def field(label, name, value="", kind="text"):
    extra = " min=1" if kind == "number" else ""
    return f'<label>{label}<input type="{kind}" name="{name}" value="{esc(value)}" required{extra}></label>'

def score():
    rows = q("SELECT * FROM reqs")
    due = [r for r in rows if r["first_replied_at"] or r["status"] == "phone" or r["first_reply_by"] < today().isoformat()]
    good = [r for r in due if r["status"] != "phone" and r["first_replied_at"] and r["first_replied_at"][:10] <= r["first_reply_by"]
            and r["first_called"] == "no"]
    waiting = [r for r in due if r["first_replied_at"] and r["first_called"] is None]
    extra = f" ({len(waiting)} waiting for your review)" if waiting else ""
    phone = sum(r["status"] == "phone" for r in rows)
    return f"Proper reply on time with no call: {len(good)} of {len(due)}{extra} · Got by phone: {phone}"

def request_row(r, people):
    """Return (sort order, html) for one request."""
    rid, status, actions = r["id"], r["status"], ""
    meta = f"{esc(r['name'])}, reply by {nice(r['reply_by'])}"
    if status == "asked":
        late = r["reply_by"] < today().isoformat()
        order = 0 if late else 3
        state = "Asked"
        if late:
            state = '<span class=late>Overdue</span>' + (", manager alerted" if r["alerted"] == r["reply_by"] else "")
        others = "".join(f'<option value="{p["id"]}">{esc(p["name"])}</option>' for p in people if p["id"] != r["engineer_id"])
        more = form(f"/phone/{rid}", "<button class=quiet>I got this by phone</button>")
        if others:
            more += form(f"/reassign/{rid}", f'<select name=engineer aria-label="New engineer">{others}</select><button class=quiet>Reassign</button>')
        actions = f"<details><summary>Options</summary><div class=actions>{more}</div></details>"
    elif status == "review":
        order, state = 1, f"Replied: {r['kind']}"
        if r["question"]:
            order, state = 2, state + ', <span class=wait>Awaiting detail</span>'
        actions = f'<a class="btn quiet" href="/review/{rid}">Review</a>'
    else:
        state = "Got by phone" if status == "phone" else "Accepted"
        if r["demand_at"]:
            order, state = 5, "Demand raised"
        else:
            order = 4
            actions = form(f"/demand/{rid}", "<button class=quiet>Mark demand raised</button>")
    return order, (f"<li><div><b>{esc(r['tower'])}, {esc(r['milestone'])}</b><div>{state}</div>"
                   f"<small>{meta}. {r['flats']} flats, {esc(r['amount'])}</small></div><div class=actions>{actions}</div></li>")

@app.get("/")
def home():
    people = q("SELECT * FROM engineers WHERE chat_id IS NOT NULL AND role='engineer'")
    rows = sorted((request_row(r, people) + (r["reply_by"],) for r in
                   q("SELECT r.*, e.name FROM reqs r JOIN engineers e ON e.id=r.engineer_id")), key=lambda x: (x[0], x[2]))
    open_rows = "".join(h for o, h, _ in rows if o < 5)
    done = [h for o, h, _ in rows if o == 5]
    out = '<div class=head><h1>Site requests</h1><a class=btn href="/ask">Ask site</a></div>'
    out += f"<ul class=list>{open_rows}</ul>" if open_rows else "<p>No open requests.</p>"
    if done:
        out += f"<details><summary>Demand raised ({len(done)})</summary><ul class=list>{''.join(done)}</ul></details>"
    return page(out + f"<p class=muted>{score()}</p>")

@app.route("/engineers", methods=["GET", "POST"])
def engineers():
    if request.method == "POST":
        role = "manager" if request.form.get("role") == "manager" else "engineer"
        q("INSERT INTO engineers(name, tower, code, role) VALUES(?,?,?,?)",
          (request.form["name"].strip(), request.form["tower"].strip(), secrets.token_urlsafe(9), role))
        return redirect("/engineers")
    rows = ""
    for e in q("SELECT * FROM engineers ORDER BY chat_id IS NOT NULL, name"):
        who = "Project manager" if e["role"] == "manager" else f"Site engineer, {esc(e['tower'])}"
        joined = (f"Joined as @{esc(e['tg_name'])}" if e["chat_id"] else
                  f"Send this one-time link:<br><code>https://t.me/{BOT_USERNAME}?start={e['code']}</code>")
        rows += f"<li><div><b>{esc(e['name'])}</b><br><small>{who}</small></div><div>{joined}</div></li>"
    add = form("/engineers", field("Name", "name") + field("Tower (manager: type All)", "tower")
               + "<label>Role<select name=role><option value=engineer>Site engineer</option><option value=manager>Project manager</option></select></label><button>Add person</button>", "fields")
    return page(f"<h1>People</h1><ul class=list>{rows}</ul><h1>Add a person</h1>{add}")

@app.route("/ask", methods=["GET", "POST"])
def ask():
    error = ""
    if request.method == "POST":
        f = request.form
        e = q("SELECT * FROM engineers WHERE id=? AND chat_id IS NOT NULL AND role='engineer'", (f["engineer"],), one=True)
        milestone = f["milestone"].strip()
        if not e:
            error = "Pick an engineer who has joined."
        elif q("SELECT id FROM reqs WHERE tower=? AND milestone=? AND status NOT IN " + CLOSED, (e["tower"], milestone), one=True):
            error = "There is already an open request for this milestone."
        else:
            by = date.fromisoformat(f["reply_by"]).isoformat()
            rid = q("""INSERT INTO reqs(engineer_id,tower,milestone,photo_must,flats,amount,reply_by,first_reply_by,status,asked_at)
                       VALUES(?,?,?,?,?,?,?,?,'asked',?)""",
                    (e["id"], e["tower"], milestone, f["photo_must"].strip(), int(f["flats"]), f["amount"].strip(), by, by, now()))
            if send_request(rid):
                return redirect("/")
            q("DELETE FROM reqs WHERE id=?", (rid,))
            error = "Telegram did not accept the message. Check the terminal."
    people = q("SELECT * FROM engineers WHERE chat_id IS NOT NULL AND role='engineer'")
    if not people:
        return page('<h1>Ask site</h1><p>No engineer has joined yet.</p><a class=btn href="/engineers">Add a person</a>')
    # keep what was typed if the request could not be sent
    typed = request.form
    opts = "".join(f'<option value="{e["id"]}"{" selected" if typed.get("engineer") == str(e["id"]) else ""}>{esc(e["name"])}, {esc(e["tower"])}</option>' for e in people)
    inner = (f"<label>Site engineer<select name=engineer>{opts}</select></label>"
             + "".join(field(label, name, typed.get(name, ""), kind) for label, name, kind in (
                 ("Milestone", "milestone", "text"), ("What the photo must show", "photo_must", "text"),
                 ("Flats waiting", "flats", "number"), ("Amount waiting", "amount", "text")))
             + field("Reply by", "reply_by", typed.get("reply_by") or (today() + timedelta(days=2)).isoformat(), "date")
             + "<button>Ask site</button>")
    message = f"<p class=error role=alert>{error}</p>" if error else ""
    return page(f"<h1>Ask site</h1>{message}" + form("/ask", inner, "fields"))

@app.get("/review/<int:rid>")
def review(rid):
    r = q("SELECT * FROM reqs WHERE id=? AND status='review'", (rid,), one=True)
    if not r:
        return redirect("/")
    out = f"<h1>{esc(r['tower'])}, {esc(r['milestone'])}</h1><p>Replied: {esc(r['kind'])}</p>"
    if r["photo"]:
        out += f'<img src="/photo/{esc(r["photo"])}" alt="Site photo">'
    out += f"<p><b>Engineer wrote:</b> {esc(r['note'])}</p>"
    if r["question"]:
        out += f"<p><span class=wait>Awaiting detail.</span> Agent asked: {esc(r['question'])}</p>"
    if r["work_date"]:
        out += f"<p>Expected finish: {nice(r['work_date'])}</p>"
    out += f"<small>Asked {r['asked_at']}, replied {r['replied_at']}</small>"
    called = ("<fieldset><legend><b>Did you call to get this?</b></legend><label><input type=radio name=called value=yes required>Yes</label>"
              "<label><input type=radio name=called value=no>No</label></fieldset>")
    default = r["work_date"] or (today() + timedelta(days=2)).isoformat()
    if r["kind"] == "Done":
        inner = (called + "<button name=action value=accept>Accept</button><details><summary>Send back instead</summary>"
                 "<label>Reason<input name=reason></label>"
                 f'<label>New reply-by date<input type=date name=reply_by value="{default}"></label>'
                 "<button class=danger name=action value=back>Send back</button></details>")
    else:
        inner = called + field("New reply-by date", "reply_by", default, "date") + "<button name=action value=again>Set date and ask again</button>"
    return page(out + form(f"/review/{rid}", inner, "fields"))

@app.post("/review/<int:rid>")
def decide(rid):
    r = q("SELECT * FROM reqs WHERE id=? AND status='review'", (rid,), one=True)
    if not r:
        return redirect("/")
    f = request.form
    action, called = f.get("action"), f.get("called")
    if called not in ("yes", "no") or action not in (("accept", "back") if r["kind"] == "Done" else ("again",)):
        abort(400)
    reason = f.get("reason", "").strip()
    if action == "back" and not reason:
        return page('<p>Write a reason before sending back. Use your browser\'s Back button.</p>')
    q("UPDATE reqs SET first_called=COALESCE(first_called, ?), reviewed_at=? WHERE id=?", (called, now(), rid))
    e = q("SELECT * FROM engineers WHERE id=?", (r["engineer_id"],), one=True)
    if action == "accept":
        q("UPDATE reqs SET status='accepted' WHERE id=?", (rid,))
        say(e["chat_id"], f"Accepted: {r['tower']} · {r['milestone']}. Thank you.")
    else:
        by = date.fromisoformat(f["reply_by"]).isoformat()
        q("UPDATE reqs SET status='asked', reply_by=?, reason=? WHERE id=?", (by, reason or None, rid))
        send_request(rid, f'Sales sent it back: "{reason}"' if action == "back" else "Sales asks again")
    return redirect("/")

@app.post("/demand/<int:rid>")
def demand(rid):
    q("UPDATE reqs SET demand_at=? WHERE id=? AND status IN " + CLOSED, (now(), rid))
    return redirect("/")

@app.post("/phone/<int:rid>")
def phone(rid):
    r = q("SELECT * FROM reqs WHERE id=? AND status='asked'", (rid,), one=True)
    if r:
        q("UPDATE reqs SET status='phone', phone_at=? WHERE id=?", (now(), rid))
        e = q("SELECT * FROM engineers WHERE id=?", (r["engineer_id"],), one=True)
        set_step(e["id"], None, None)
        say(e["chat_id"], f"Closed by Sales: {r['tower']} · {r['milestone']}. No reply needed.")
    return redirect("/")

@app.post("/reassign/<int:rid>")
def reassign(rid):
    r = q("SELECT * FROM reqs WHERE id=? AND status='asked'", (rid,), one=True)
    new = q("SELECT * FROM engineers WHERE id=? AND chat_id IS NOT NULL AND role='engineer'", (request.form["engineer"],), one=True)
    if r and new and new["id"] != r["engineer_id"]:
        old = q("SELECT * FROM engineers WHERE id=?", (r["engineer_id"],), one=True)
        q("UPDATE reqs SET engineer_id=?, reminded=NULL WHERE id=?", (new["id"], rid))
        set_step(old["id"], None, None)
        say(old["chat_id"], f"{r['tower']} · {r['milestone']} has moved to {new['name']}.")
        send_request(rid)
    return redirect("/")

@app.get("/photo/<path:name>")
def photo(name):
    return send_from_directory(PHOTOS, name)

if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Put your bot token in the .env file first (see README.md).")
    init()
    me = tg("getMe")
    if not me:
        raise SystemExit("Telegram did not accept the token, or there is no internet.")
    BOT_USERNAME = me.get("username", BOT_USERNAME)
    threading.Thread(target=poll, daemon=True).start()
    threading.Thread(target=scheduler, daemon=True).start()
    print("Follow-up agent:", "Claude" if os.environ.get("ANTHROPIC_API_KEY") else "simple rules (no API key)")
    print("Bot connected. Open http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000, debug=False)
