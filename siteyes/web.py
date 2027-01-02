"""The website, the app page and its API. Every API call works inside one workspace, taken from the signed cookie."""
import hashlib, os, re, secrets, sqlite3, time
from collections import Counter, defaultdict, deque
from pathlib import Path
from flask import Flask, abort, g, jsonify, redirect, request, send_from_directory, session
from . import backup, calls, checks, db, door, events, excel, flow, form, insights, stages, mail, talk
from .flow import Refused

SAMPLE_PICS = [f"/static/sample/{n}.jpg" for n in ("slab", "joint", "props", "tower")]
CHAT_ROLES = ("manager",)
FORMS = {"/api/upload": 5_000_000, "/api/call": 20_000_000}      # the only addresses that take a file, and how big
hits = defaultdict(deque)

def too_many(what, limit, seconds):
    """Simple limit for each visitor address."""
    key, now = (what, request.remote_addr), time.time()
    q = hits[key]
    while q and q[0] < now - seconds: q.popleft()
    if len(q) >= limit: return True
    q.append(now)
    if len(hits) > 5000: hits.clear()
    return False

def secret():
    if os.environ.get("SECRET_KEY"): return os.environ["SECRET_KEY"]
    path = db.folder() / "secret"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
        path.chmod(0o600)
    return path.read_text()

def floor_of(name):
    m = re.search(r"(\d+)\s*(?:st|nd|rd|th)?\s*(?:floor|slab)", name, re.I) or re.search(r"floor\s*(\d+)", name, re.I)
    return min(40, max(1, int(m[1]))) if m else None

def new_sample():
    ws = flow.new_workspace("Sample project", sample=True)
    for name, role in (("You", "crm"), ("Dev", "manager"), ("Sunny", "sales")): flow.add_person(ws, name, role)
    def seed(tower, name, plan, flats, photos=False, units=(), **more):
        sid = flow.add_stage(ws, tower, name, plan, flats=flats, units=units)       # no amounts: the CRM has those
        if more: db.run(f"UPDATE stages SET {','.join(k + '=?' for k in more)} WHERE id=?", *more.values(), sid)
        if photos:
            for n in range(4): db.run("INSERT INTO photos(stage_id,round,file_id) VALUES(?,1,'sample')", sid)
        return sid
    d = db.day
    ready = seed("B", "7th floor slab", d(-1), 18, True, status="crm", due=d(1), finished=d(-1), cert_no="AC-042", cert_file="sample")
    seed("A", "3rd floor flooring", d(2), 4, units=("301", "302", "303", "304"))
    late = seed("E", "4th floor slab", d(-1), 16, status="manager", due=d(-1), quiet_since=d(-1) + " 09:00", alerted=db.stamp())
    seed("B", "8th floor slab", d(22), 18, locked=1)
    raised = seed("C", "Plinth", d(-13), 12, True, status="raised", finished=d(-14), cert_no="AC-038", cert_file="sample", raised_at=d(-9))
    db.run("DELETE FROM history WHERE ws=?", ws)
    db.run("INSERT INTO delays(ws,stage_id,at,old,new,kind,words) VALUES(?,?,?,?,?,'drawings','Drawings came late from the architect')", ws, late, d(-9) + " 10:20", d(-8), d(-1))
    for sid, steps in ((ready, ((-1, "11:00", "SiteYes", "ask", f"Reply by {db.nice(d(0))}"), (-1, "17:40", "SiteYes", "finish", f"Finished {db.nice(d(-1))}"))),
                       (raised, ((-14, "11:00", "SiteYes", "ask", f"Reply by {db.nice(d(-13))}"), (-13, "12:15", "SiteYes", "finish", f"Finished {db.nice(d(-14))}"), (-9, "10:05", "CRM team", "raise", ""))),
                       (late, ((-9, "09:30", "SiteYes", "ask", f"Reply by {db.nice(d(-8))}"), (-9, "10:20", "SiteYes", "delay", f"New date {db.nice(d(-1))}"), (-1, "09:00", "SiteYes", "ask", f"Reply by {db.nice(d(0))}")))):
        for n, at, who, what, detail in steps: db.run("INSERT INTO history(ws,stage_id,at,who,action,detail) VALUES(?,?,?,?,?,?)", ws, sid, f"{d(n)} {at}", who, what, detail)
    dev = flow.people(ws, "manager")[0]["id"]
    for sid, lines in ((raised, ((-14, "11:00", 0, "Is Tower C, Plinth finished?", 0), (-14, "12:05", 1, "Finished today", 0), (-13, "11:50", 1, "", 4), (-13, "12:15", 1, "Certificate AC-038", 0))),
                       (late, ((-9, "09:30", 0, "Is Tower E, 4th floor slab finished?", 0), (-9, "10:20", 1, f"Drawings came late from the architect. Slab by {db.nice(d(-1))}", 0))),
                       (ready, ((-1, "11:00", 0, "Is Tower B, 7th floor slab finished?", 0), (-1, "14:20", 1, "Finished today", 0), (-1, "17:30", 1, "", 4), (-1, "17:40", 1, "Certificate AC-042", 0)))):
        for n, at, mine, text, photos in lines: db.run("INSERT INTO messages(ws,person_id,stage_id,mine,text,photos,at) VALUES(?,?,?,?,?,?,?)", ws, dev, sid, mine, text, photos, f"{d(n)} {at}")
    s = flow.stage(ws, late)
    talk.announce(s)
    db.run("INSERT INTO history(ws,stage_id,at,who,action,detail) VALUES(?,?,?,'SiteYes','no reply','No reply from Dev for 1 day')", ws, s["id"], db.stamp())
    return db.row("SELECT * FROM workspaces WHERE id=?", ws)

def story(s):
    """What happened, with the project manager's own words, so a wrong reading can be seen."""
    did = db.rows("SELECT at,who,action,detail,id,seq FROM history WHERE stage_id=? AND action NOT LIKE 'chose: ask' ORDER BY id DESC LIMIT 30", s["id"])
    wrote = db.rows("SELECT m.at,COALESCE(p.name,m.who,'Project manager') who,'wrote' action,m.text detail,m.photos,m.id,m.seq FROM messages m LEFT JOIN people p ON p.id=m.person_id WHERE m.stage_id=? AND m.mine=1 AND (m.text<>'' OR m.photos>0) ORDER BY m.id DESC LIMIT 30", s["id"])
    wrote = [x for m in wrote for x in ([{**m, "detail": ""}, {**m, "photos": 0}] if m["photos"] and m["detail"] else [m])]       # a caption is one line, its photos another
    for m in wrote: m["detail"] = m["detail"] or f"{m['photos']} photo{'s' if m['photos'] != 1 else ''}"
    lines, order = [], lambda x: (x["at"], 1, x["seq"]) if x["seq"] else (x["at"], 0, 0 if x["action"] in ("added", "ask", "not delivered", "delivered") else 1 if x["action"] == "wrote" else 2)
    for x in sorted(wrote[::-1] + did[::-1], key=order):
        sent = x["action"] == "wrote" and x["photos"] and x["detail"].endswith(("photo", "photos"))
        if sent and lines and lines[-1]["action"] == "sent" and lines[-1]["at"] == x["at"]: lines[-1]["n"] += x["photos"]       # an album is one line
        else: lines.append({**x, "action": "sent" if sent else x["action"], "n": x.get("photos") or 0})
    for x in lines:
        if x["action"] == "sent": x["detail"] = f"{x['n']} photo{'s' if x['n'] != 1 else ''}"
    return [{k: x[k] for k in ("at", "who", "action", "detail")} for x in lines][-40:]

def reply(s):
    """What he wrote since he was asked, while the answer is not complete. So the CRM team sees that he is on it."""
    if s["status"] != "manager": return None
    since = db.row("SELECT at FROM history WHERE stage_id=? AND action IN ('ask','early','delivered','send_back','take_back') ORDER BY id DESC LIMIT 1", s["id"])
    last = db.row("SELECT text, photos FROM messages WHERE stage_id=? AND mine=1 AND at>=? ORDER BY id DESC LIMIT 1", s["id"], since["at"] if since else "")
    return last and (last["text"] or f"{last['photos']} photo{'s' if last['photos'] != 1 else ''}")

def state(**more):
    events.seen(g.ws)
    w, items = g.ws, []
    for s in db.rows("SELECT * FROM stages WHERE ws=? ORDER BY id", w["id"]):
        n, pics, p = floor_of(s["name"]), flow.photos(s), talk.contact(s)
        moves = db.rows("SELECT * FROM delays WHERE stage_id=? ORDER BY id", s["id"])
        real = [m for m in moves if m["new"]]
        logged = db.rows("SELECT * FROM calls WHERE stage_id=? ORDER BY id DESC LIMIT 10", s["id"])
        items.append({"id": s["id"], "t": s["tower"], "n": n or 1, "nf": not n, "frame": stages.kind(s["name"]) in ("slab", "base", None), "whole": not n and stages.kind(s["name"]) not in ("slab", "base"), "units": s["units"], "shots": stages.labels(s["name"]), "m": flow.title(s), "amt": s["amount"], "price": s["price"], "share": s["share"], "flats": s["flats"], "plan": s["plan"], "askon": s["ask_on"], "lock": bool(s["locked"]),
                      "st": s["status"], "due": s["due"], "fin": s["finished"], "cert": s["cert_no"], "raised": s["raised_at"], "why": s["blocked"], "back": s["sent_back"],
                      "q": None if talk.unsent(s, p) else s["question"], "unsent": talk.unsent(s, p), "hascert": bool(s["cert_file"]), "alert": bool(s["alerted"]) and s["status"] == "manager", "since": s["quiet_since"], "pm": p and p["name"], "pmid": p and p["id"], "phone": p and p["phone"],
                      "done": s["done_on"], "certpdf": (s["cert_file"] or "").endswith(".pdf"),
                      "moved": {"n": len(real), "old": real[-1]["old"], "new": real[-1]["new"], "kind": real[-1]["kind"], "words": real[-1]["words"], "restart": real[-1]["restart"], "dates": [real[0]["old"], *(m["new"] for m in real)]} if real else None, "kinds": (moves[-1]["kind"] or "") if moves else "",
                      "undo": calls.can_undo(s, logged[0] if logged else None), "needcert": not flow.cert_ok(s), "certdue": not s["cert_file"] and flow.cert_rule(w["id"]) != "none", "calls": [{k: c[k] for k in ("at", "who", "words", "summary", "voice")} for c in logged], "photos": SAMPLE_PICS[:len(pics)] if w["sample"] else [f"/photo/{x['id']}" for x in pics if x["name"]],
                      "certurl": f"/cert/{s['id']}" if s["cert_file"] and s["cert_file"] != "sample" else None,
                      "log": story(s), "reply": reply(s)})
    chats = {}
    if w["sample"]:
        for p in db.rows("SELECT * FROM people WHERE ws=?", w["id"]):
            if p["role"] in CHAT_ROLES:
                chats[p["role"]] = db.rows("SELECT mine,text,photos,stage_id stage FROM messages WHERE person_id=? ORDER BY id DESC LIMIT 40", p["id"])[::-1]
                chats[p["role"] + "_step"] = p["step"]
                asked = p["step"] in (*form.STEPS, "units") and db.row("SELECT * FROM stages WHERE id=? AND ws=?", p["stage_id"], w["id"])
                chats["quick"] = {"stage": asked["id"], "buttons": form.buttons(asked, p["step"])} if asked else None
    return jsonify(**more, today=db.today().isoformat(), items=items, chats=chats, me={"upload": excel.last(w["id"]) if g.role == "crm" else None, "sample": bool(w["sample"]), "workspace": w["name"], "role": g.role, "name": g.name, "hear": calls.can_hear(), "pics": SAMPLE_PICS if w["sample"] else [],
                       "told": bool(db.row("SELECT 1 FROM feedback WHERE ws=?", w["id"])), "why": [{"kind": k, "n": n} for k, n in sorted(Counter(k for d in db.rows("SELECT kind FROM delays WHERE ws=? AND kind IS NOT NULL", w["id"]) for k in d["kind"].split(",")).items(), key=lambda x: (-x[1], x[0]))],
                       "todo": [] if w["sample"] or g.role != "crm" else door.todo(w["id"], g.person)})

def create_app():
    db.init()
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.secret_key = secret()
    if os.environ.get("BEHIND_PROXY") == "1":       # the host's proxy adds exactly one address
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.config.update(MAX_CONTENT_LENGTH=100_000, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=os.environ.get("HTTPS", "0") == "1",
                      PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 30, SEND_FILE_MAX_AGE_DEFAULT=3600)

    def enter():
        """Who is this? Only the signed cookie decides the workspace."""
        if session.get("uid"):
            p = db.row("SELECT * FROM people WHERE id=? AND pw IS NOT NULL", session["uid"])
            if not p or door.mark(p) != session.get("mark"): return False
            g.ws, g.role, g.name, g.person = db.row("SELECT * FROM workspaces WHERE id=?", p["ws"]), p["role"], p["name"], p
            return True
        w = session.get("key") and db.row("SELECT * FROM workspaces WHERE key=? AND sample=1", session["key"])
        if not w: return False
        g.ws, g.role, g.name = w, "crm", "You"
        return True

    @app.before_request
    def guard():
        if request.path.startswith("/api/") and request.method == "POST" and (request.headers.get("X-SiteYes") != "1" or not request.is_json and request.path not in FORMS):
            abort(403)      # another site cannot send this header
        if request.path.startswith(("/api/", "/photo/", "/cert/")) and request.path != "/api/sample" and not enter():
            return jsonify(error="Please log in again." if session.get("uid") else "Please start again.", login=bool(session.get("uid"))), 401
        if request.path.startswith("/api/") and request.method == "POST" and request.path != "/api/sample":
            if too_many("post", 600, 60): return jsonify(error="Too many taps. Please wait a minute."), 429
            form = request.path in FORMS and not request.is_json
            if form: request.max_content_length = FORMS[request.path]
            body = request.form.to_dict() if form else request.get_json(silent=True)
            if not isinstance(body, dict): abort(400)
            g.body = body
            if g.ws["sample"] and body.get("as") in ("crm", "sales", *CHAT_ROLES): g.role = body["as"]     # only a sample lets you switch

    @app.after_request
    def headers(r):
        r.headers.update({"X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "X-Frame-Options": "DENY",
                          "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"})
        if app.config["SESSION_COOKIE_SECURE"]: r.headers["Strict-Transport-Security"] = "max-age=31536000"
        if not request.path.startswith("/static") and request.path != "/healthz" or request.path.startswith(("/api/", "/app", "/photo", "/cert")): r.headers["Cache-Control"] = "no-store"
        return r

    @app.errorhandler(Refused)
    def refused(e): return jsonify(error=str(e)), 409

    def html(name):
        """The page, asking for its script by version. Scripts are kept for an hour, and an old one must never run on a new page."""
        here = Path(app.static_folder)
        return re.sub(r"/static/(\w+\.(?:js|css))", lambda m: f"{m[0]}?v={hashlib.sha256((here / m[1]).read_bytes()).hexdigest()[:10]}", (here / f"{name}.html").read_text("utf-8"))

    def mine(): return bool(enter() and not g.ws["sample"])

    @app.get("/")
    def site():
        """The home page. Someone who is logged in gets a way back to their project instead of Sign up and Log in."""
        text = html("site")
        if mine():
            text = re.sub("<!--try-->.*?<!--/try-->", "", text)
            text = re.sub("<!--in-->.*?<!--/in-->", '<a class="enter" href="/app">Your project</a>', text)
            text = re.sub("<!--start-->.*?<!--/start-->", '<a class="btn main" href="/app">Open your project</a>', text)
        return text

    @app.get("/app")
    def page():
        """The real project. A visitor sees the home page first, and a link from an email asks for a login."""
        if mine(): return html("app")
        return redirect("/login" if session.get("uid") or request.args.get("stage") else "/")

    @app.get("/sample")
    def sample_page(): return redirect("/app") if mine() else html("app")

    @app.get("/healthz")
    def health():
        db.row("SELECT 1")
        return "ok"

    @app.post("/api/sample")
    def sample():
        if too_many("sample", int(os.environ.get("SAMPLES_PER_HOUR", "200")), 3600): return jsonify(error="Many samples were started from this network. Please try again in an hour."), 429
        g.ws, g.role, g.name = new_sample(), "crm", "You"
        session.clear(); session.permanent = True; session["key"] = g.ws["key"]
        return state()

    app.get("/api/state")(lambda: state())

    def sid():
        try: return int(g.body.get("stage"))
        except (TypeError, ValueError): raise Refused("That stage was not found.")

    @app.post("/api/act")
    def act():
        if g.role != "crm": raise Refused("Only the CRM team can do that.")
        what = g.body.get("action")
        if what == "resend":
            s = flow.stage(g.ws["id"], sid())
            if talk.unsent(s, talk.contact(s)): talk.announce(s)
            return state()
        if what not in ("ask", "plan", "lock", "send_back", "raise", "unraise"): raise Refused("SiteYes cannot do that.")
        s = flow.act(g.ws["id"], sid(), "crm", what, who=g.name if not g.ws["sample"] else "CRM team", plan=g.body.get("plan"), locked=g.body.get("locked"), why=str(g.body.get("why") or ""))
        if what == "send_back": mail.queue(s, "CORRECTED", note=f"No longer ready. Proof sent back: {s['sent_back']}")
        if what in ("ask", "send_back"): talk.announce(s)
        return state()

    @app.post("/api/call")
    def call():
        """What was said on a call: typed, or a recording that is turned into text and not kept."""
        if g.role not in ("crm", "sales"): raise Refused("Only the CRM team and Sales can do that.")
        s, f = flow.stage(g.ws["id"], sid()), request.files.get("file")
        if f and too_many("voice", 10, 3600): raise Refused("Too many recordings this hour. Please type what was said.")
        words = calls.transcribe(f.read(), f.filename or "") if f else str(g.body.get("text") or "")
        if str((request.form if f else g.body).get("all") or "") in ("1", "True"): calls.log_all([s, *calls.also(s)], me(), words, bool(f))
        else: calls.log(s, me(), words, bool(f))
        return state()

    def me(): return {"sales": "Sales"}.get(g.role, "CRM team") if g.ws["sample"] else g.name

    @app.post("/api/call/undo")
    def call_undo():
        if g.role not in ("crm", "sales"): raise Refused("Only the CRM team and Sales can do that.")
        calls.undo(flow.stage(g.ws["id"], sid()), me(), None if g.role == "crm" else me())
        return state()

    @app.post("/api/feedback")
    def feedback():
        text = str(g.body.get("text") or "").strip()[:500]
        if not checks.has_words(text): raise Refused("Type a few words first.")
        if too_many("feedback", 10, 3600): raise Refused("Thank you. We have your notes for now.")
        db.run("INSERT INTO feedback(ws,sample,at,role,text) VALUES(?,?,?,?,?)", g.ws["id"], g.ws["sample"], db.stamp(), g.role, text)
        events.track(g.ws["id"], "feedback_given")
        return state()

    def worth(b):
        """Returns (price of all the flats, share, flats) from one flat's price, the flats sold and this stage's share."""
        try:
            each, share, flats = float(b.get("each") or 0), float(b.get("share") or 0), float(b.get("flats") or 0)
            if not flats.is_integer(): raise Refused("The number of flats must be a whole number.")
            flats = int(flats)
        except (TypeError, ValueError, OverflowError): raise Refused("Price, flats and share must be numbers.")
        if not 0 <= each <= 1000 or not 0 <= flats <= 5000: raise Refused("Check the flat price and the number of flats.")
        if not 0 <= share <= 100: raise Refused("The share must be between 0 and 100%.")
        if (each or share) and not (each and share and flats): raise Refused("To work out the demand, give all three: flat price, flats sold and this stage's share.")
        return round(each * flats, 6), share, flats

    @app.post("/api/amount")
    def amount():
        if g.role != "crm": raise Refused("Only the CRM team can do that.")
        price, share, flats = worth(g.body)
        if not price: raise Refused("Give the flat price, flats sold and this stage's share.")
        flow.set_amount(g.ws["id"], sid(), price, share, flats, me())
        return state()

    @app.post("/api/stage")
    def stage():
        if g.role != "crm": raise Refused("Only the CRM team can do that.")
        b = g.body
        tower, name = checks.tower(b.get("tower")), checks.stage(b.get("name"))
        if db.row("SELECT COUNT(*) n FROM stages WHERE ws=?", g.ws["id"])["n"] >= 500: raise Refused("This project already has 500 stages.")
        if not stages.on_site(name): raise Refused(f"{name}: {stages.NO_SITE_WORK}.")
        units = stages.flats(b.get("units"))
        if b.get("units") and (no := stages.wrong_flats(b.get("units"))): raise Refused(no)
        price, share, flats = worth({**b, "flats": len(units) or b.get("flats")})
        try: flow.add_stage(g.ws["id"], tower, name, flow.past(b.get("plan"), "planned date").isoformat(), flats=flats, price=price, share=share, units=units)
        except sqlite3.IntegrityError: raise Refused("That stage is already on your list.")
        return state()

    @app.get("/api/insights")
    def insight():
        if g.role not in ("crm", "sales"): raise Refused("Only the office team can see this.")
        return jsonify(insights.report(g.ws["id"], 0 if request.args.get("days") == "0" else 30))

    @app.post("/api/stage/remove")
    def remove():
        if g.role != "crm": raise Refused("Only the CRM team can do that.")
        s = flow.stage(g.ws["id"], sid())
        p = talk.contact(s) if s["status"] == "manager" else None
        flow.remove(g.ws["id"], s["id"])
        if p: talk.tell(p, f"You can ignore {flow.title(s)}. The CRM team took it off the list.")
        return state()

    @app.post("/api/upload")
    def upload():
        if g.role != "crm": raise Refused("Only the CRM team can do that.")
        if too_many("upload", 20, 600): raise Refused("Too many uploads. Please wait ten minutes.")
        f = request.files.get("file")
        if not f and not g.body.get("sample"): raise Refused("Choose a file first.")
        return state(upload=excel.load(g.ws["id"], f.filename or "", f.read()) if f else excel.load(g.ws["id"], "sample.csv", excel.sample()))

    @app.post("/api/upload/undo")
    def upload_undo():
        if g.role != "crm": raise Refused("Only the CRM team can do that.")
        return state(kept=excel.undo(g.ws["id"]))

    @app.errorhandler(413)
    def too_big(e): return jsonify(error="This recording is over 20 MB. Send the important part, or type it." if request.path == "/api/call" else "This file is over 5 MB. Keep only the plan sheet and try again."), 413

    # The sample chat stands in for Telegram. Real people answer in Telegram only.
    def chatting():
        if not g.ws["sample"] or g.role not in CHAT_ROLES: raise Refused("Please answer in Telegram.")
        return db.row("SELECT * FROM people WHERE ws=? AND role=?", g.ws["id"], g.role), flow.stage(g.ws["id"], sid())

    @app.post("/api/tap")
    def tap():
        p, s = chatting()
        talk.tap(p, s, str(g.body.get("what")))
        return state()

    @app.post("/api/reply")
    def reply():
        p, s = chatting()
        text, n = str(g.body.get("text") or "").strip()[:500], 4 if g.body.get("photos") else 0
        if not n and not g.body.get("cert") and form.typed(p, text): return state()
        talk.reply(p, s, text, [("sample", None)] * n, "sample" if g.body.get("cert") else None)
        talk.settle(p, s["id"], text)
        return state()

    @app.get("/photo/<int:pid>")
    def photo(pid):
        x = db.row("SELECT p.name FROM photos p JOIN stages s ON s.id=p.stage_id WHERE p.id=? AND s.ws=?", pid, g.ws["id"])
        return send_from_directory((db.folder() / "photos").resolve(), x["name"]) if x and x["name"] else abort(404)

    @app.get("/cert/<int:stage_id>")
    def cert(stage_id):
        s = flow.stage(g.ws["id"], stage_id)
        return send_from_directory((db.folder() / "photos").resolve(), s["cert_file"].split(":")[2]) if s["cert_file"] and s["cert_file"].count(":") == 2 else abort(404)

    door.add_pages(app, enter, too_many)
    return app
