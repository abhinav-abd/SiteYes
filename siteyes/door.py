"""Sign-up, login, invites and people. Plain pages that work without JavaScript."""
import hashlib, hmac, os, re, secrets, sqlite3
from urllib.parse import quote
from flask import abort, g, redirect, request, session, send_file
from markupsafe import Markup, escape
from werkzeug.security import check_password_hash, generate_password_hash
from . import backup, db, events, flow, hear, mail

ROLES = {"manager": "Project manager", "crm": "CRM team", "sales": "Sales"}
WEB_ROLES = ("crm", "sales")
NOBODY = generate_password_hash(secrets.token_hex(8))      # so a wrong email takes as long as a wrong password
CSS = """:root{--deep:#0a2a1e;--ink:#0b1f17;--pale:#f3f2ed;--line:#cfcec6;--orange:#ff6b2c}*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--orange);color:var(--ink);font:400 17px/1.45 Archivo,Arial,sans-serif}main{width:min(560px,100% - 32px);margin:5vh auto 40px;background:var(--pale);border-radius:8px;padding:clamp(22px,5vw,42px)}
.logo{font-weight:900;font-stretch:120%;font-size:24px;letter-spacing:-.04em;text-decoration:none;display:inline-block;margin-bottom:26px}a{color:inherit;text-underline-offset:4px}
h1{font-weight:850;font-stretch:120%;font-size:clamp(28px,6vw,38px);line-height:1;letter-spacing:-.025em;margin:0 0 14px}h2{font-size:20px;font-weight:800;font-stretch:112%;margin:34px 0 10px}p{margin:0 0 14px}
form{display:grid;gap:14px;margin:18px 0}label{display:grid;gap:5px;font-weight:650}label small{font-weight:400;color:#55625b}input,select{font:inherit;border:2px solid var(--ink);background:#fff;border-radius:4px;min-height:52px;padding:0 12px;width:100%}
button{font:750 18px Archivo,sans-serif;min-height:58px;padding:0 20px;border:0;border-radius:4px;background:var(--deep);color:#fff;cursor:pointer}.quiet{background:#dddcd6;color:var(--ink);min-height:44px;font-size:16px}
:focus-visible{outline:3px solid var(--ink);outline-offset:2px}.err{color:#a52d0b;font-weight:650}ul{list-style:none;margin:0;padding:0;border-top:2px solid var(--ink)}li{border-bottom:1px solid var(--line);padding:14px 0;display:grid;gap:6px}
li b{font-weight:700}li span{color:#55625b}.wa{display:inline-flex;align-items:center;min-height:44px;font-weight:650}.todo{background:#fff;border:1px solid var(--line);border-radius:4px;padding:14px 18px;margin:0 0 18px}.todo ol{margin:6px 0 0;padding-left:20px}.todo li{display:list-item;border:0;padding:4px 0}
li form{display:flex;flex-wrap:wrap;gap:8px;margin:0}code{background:#fff;border:1px solid var(--line);border-radius:4px;padding:9px 11px;font-size:15px;overflow-wrap:anywhere;user-select:all}
table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:9px 0;border-bottom:1px solid var(--line);font-weight:400}td{text-align:right;font-weight:700;font-variant-numeric:tabular-nums}"""

def mark(p):
    """Changes with the password, so a new password logs every other device out."""
    return hashlib.sha256((p["pw"] or "").encode()).hexdigest()[:16]

def page(title, body, status=200):
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>{escape(title)}, SiteYes</title>'
            f'<link rel="stylesheet" href="/static/font.css"><link rel="icon" href="/static/icon.svg"><style>{CSS}</style></head><body><main><a class="logo" href="/">SiteYes</a>{body}</main></body></html>'), status

def token():
    session.setdefault("csrf", secrets.token_hex(16))
    return Markup('<input type="hidden" name="csrf" value="{}">').format(session["csrf"])

def field(label, name, kind="text", value="", note="", **more):
    extra = Markup(" ").join(Markup('{}="{}"').format(k.replace("_", "-"), v) for k, v in more.items())
    return Markup('<label for="{n}">{l}{s}<input id="{n}" name="{n}" type="{k}" value="{v}" required {e}></label>').format(n=name, l=label, k=kind, v=value, e=extra, s=Markup("<small>{}</small>").format(note) if note else "")

def phone(text):
    text = re.sub(r"[^\d+ ]", "", text or "").strip()[:20]
    return text if len(re.sub(r"\D", "", text)) >= 8 else ""

def error(text): return Markup('<p class="err" role="alert">{}</p>').format(text) if text else ""

def problem(password, email=""):
    if len(password) < 10: return "Use at least 10 characters for the password."
    if len(password) > 200: return "That password is too long."
    if password.lower() in ("1234567890", "password123", "0123456789", email.lower()): return "Please choose a password that is harder to guess."

def log_in(p):
    session.clear()
    session.permanent = True
    session["uid"], session["mark"] = p["id"], mark(p)

def invite(p):
    if p["role"] in WEB_ROLES: return request.url_root.rstrip("/") + "/join/" + p["code"]
    return tg_link(p["code"])

def alerts_link(p):
    """The CRM person's own link for alerts in Telegram."""
    if not p["tgcode"]:
        p["tgcode"] = secrets.token_urlsafe(12)
        db.run("UPDATE people SET tgcode=? WHERE id=?", p["tgcode"], p["id"])
    return tg_link(p["tgcode"])

def todo(ws, me):
    """What still stops SiteYes from working on a real project. Each is (words, link)."""
    pms = db.rows("SELECT * FROM people WHERE ws=? AND role='manager'", ws)
    out = [] if pms else [("Add your project manager", "/people#add")]
    out += [(f"Send {p['name']} the Telegram link", "/people") for p in pms if not p["chat_id"]]
    out += [(f"Add {p['name']}’s phone number, for when there is no reply", "/people") for p in pms if not p["phone"]]
    if not me["chat_id"] and alerts_link(me): out.append(("Turn on your own alerts in Telegram, or you will miss it when someone should call", alerts_link(me)))
    return out

def mail_part():
    """Where the CRM team turns on stage updates by email."""
    if not mail.on(): return ""
    w, act = g.ws, lambda what, words, more="", quiet=True: Markup('<form method="post">{}<input type="hidden" name="what" value="{}">{}<button{}>{}</button></form>').format(token(), what, more, Markup(' class="quiet"') if quiet else "", words)
    out = Markup("<h2 id=\"mail\">Stage updates by email</h2><p>SiteYes sends one email when a stage is ready, delayed or blocked, or when nobody replied for a day. Every email has the same layout, so your CRM can filter it.</p>")
    if w["crm_email"]:
        last = db.row("SELECT * FROM outbox WHERE ws=? AND (sent_at IS NOT NULL OR error IS NOT NULL) ORDER BY id DESC LIMIT 1", w["id"])
        out += Markup("<p>On for <b>{}</b>.{}</p>").format(w["crm_email"], "" if not last else f" Last sent {db.nice(last['sent_at'])}, {last['sent_at'][11:]}." if last["sent_at"] else f" The last email was not sent. {last['error']}")
        out += act("mail_test", "Send a test email", quiet=False) + act("mail_off", "Turn off")
    if w["mail_new"]: return out + Markup("<p>We sent a 6 digit code to <b>{}</b>.</p>").format(w["mail_new"]) + act("mail_code", "Turn on email updates", field("Code", "code", inputmode="numeric", maxlength=6), False) + act("mail_stop", "Use another address")
    return out + act("mail_new", "Send me a code", field("Change the email address" if w["crm_email"] else "CRM team’s email address", "address", "email", maxlength=120), bool(w["crm_email"]))

def mail_change(what, f, too_many):
    """Returns (what went wrong, what went right)."""
    ws = g.ws["id"]
    if what in ("mail_new", "mail_test") and too_many("mail", 6, 3600): return "Too many emails this hour. Please try later.", ""
    if what == "mail_new":
        to = f("address").lower()
        if not re.fullmatch(r"[^@\s<>,;\"]+@[^@\s<>,;\"]+\.[a-z]{2,}", to): return "Check the email address.", ""
        return mail.send_code(ws, to), "Code sent. Check the inbox and the spam folder."
    if what == "mail_code":
        if too_many("mailcode", 8, 900): return "Too many tries. Please wait 15 minutes.", ""
        if not g.ws["mail_code"] or not hmac.compare_digest(f("code").encode(), g.ws["mail_code"].encode()): return "That code is not right.", ""
        db.run("UPDATE workspaces SET crm_email=mail_new, mail_new=NULL, mail_code=NULL WHERE id=?", ws)
        return "", "Email updates are on."
    if what == "mail_test" and g.ws["crm_email"]: return mail.example(ws), "Test email sent. Check the inbox and the spam folder."
    if what == "mail_stop": db.run("UPDATE workspaces SET mail_new=NULL, mail_code=NULL WHERE id=?", ws)
    if what == "mail_off":
        db.run("DELETE FROM outbox WHERE ws=? AND sent_at IS NULL", ws)
        db.run("UPDATE workspaces SET crm_email=NULL WHERE id=?", ws)
        return "", "Email updates are off."
    return "", ""

CERT = {"required": "Wait for it before a demand", "later": "Raise the demand first, collect it later", "none": "We do not use it for demands"}
def cert_part():
    rule = flow.cert_rule(g.ws["id"])
    return Markup('<h2>Architect’s certificate</h2><form method="post">{}<input type="hidden" name="what" value="cert"><label for="cert">For each stage<select id="cert" name="cert">{}</select></label><button class="quiet">Save</button></form>').format(
        token(), Markup("").join(Markup('<option value="{}"{}>{}</option>').format(k, Markup(" selected") if k == rule else "", v) for k, v in CERT.items()))

def tg_link(code):
    """Empty until we know our own bot's name, so a code never goes to someone else's bot."""
    name = os.environ.get("BOT_USERNAME")
    return f"https://t.me/{name}?start={code}" if name else ""

def admin_ok(given):
    key = os.environ.get("ADMIN_KEY", "")
    return len(key) >= 16 and hmac.compare_digest(key.encode(), (given or "").encode())

def add_pages(app, enter, too_many):
    def posted():
        """True for a form sent from our own page."""
        if request.method != "POST": return False
        if not hmac.compare_digest(session.get("csrf", "none"), request.form.get("csrf", "")): abort(403, "This page is old. Go back, reload and try again.")
        return True

    def need(*roles):
        if not enter() or g.ws["sample"]: return redirect("/login")
        if roles and g.role not in roles: abort(403)

    f = lambda name: request.form.get(name, "").strip()

    @app.route("/signup", methods=["GET", "POST"])
    def signup():
        wrong = ""
        if posted():
            email, pw = f("email").lower(), request.form.get("password", "")
            if too_many("signup", 60, 3600): wrong = "Too many sign-ups from this network. Please try again in an hour."
            elif not f("name") or not f("project"): wrong = "Give your name and the project's name."
            elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 200: wrong = "Check the email address."
            elif wrong := problem(pw, email): pass
            elif db.row("SELECT 1 FROM people WHERE email=?", email): wrong = "That email already has an account. Log in instead."
            else:
                ws = flow.new_workspace(f("project")[:80])
                _, pid = db.run("INSERT INTO people(ws,name,role,email,pw) VALUES(?,?,'crm',?,?)", ws, f("name")[:60], email, generate_password_hash(pw))
                log_in(db.row("SELECT * FROM people WHERE id=?", pid))
                return redirect("/people")
        return page("Sign up", Markup('<h1>Use SiteYes on your project</h1><p>You will be the CRM team for this project. Next, you add your project manager.</p>{}<form method="post">{}{}{}{}{}<button>Create project</button></form><p><a href="/login">I have an account</a></p><p>By signing up you agree to how we <a href="/privacy">keep your data</a>.</p>').format(
            error(wrong), token(), field("Your name", "name", value=f("name"), maxlength=60, autocomplete="name"), field("Project name", "project", value=f("project"), maxlength=80),
            field("Work email", "email", "email", f("email"), autocomplete="email"), field("Password", "password", "password", note="At least 10 characters", minlength=10, autocomplete="new-password")), 400 if wrong else 200)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        wrong = ""
        if posted():
            email = f("email").lower()
            if too_many("login", 60, 900) or too_many("login " + email, 8, 900): wrong = "Too many tries. Please wait 15 minutes."
            else:
                p = db.row("SELECT * FROM people WHERE email=?", email)
                if check_password_hash(p["pw"] if p else NOBODY, request.form.get("password", "")) and p:
                    log_in(p)
                    return redirect("/app")
                wrong = "That email and password do not match."
        return page("Log in", Markup('<h1>Log in</h1>{}<form method="post">{}{}{}<button>Log in</button></form><p><a href="/signup">Start a new project</a></p><p>Forgot the password? Ask a CRM team member on your project for a new link.</p>').format(
            error(wrong), token(), field("Work email", "email", "email", f("email"), autocomplete="email"), field("Password", "password", "password", autocomplete="current-password")), 400 if wrong else 200)

    @app.post("/logout")
    def logout():
        posted()
        session.clear()
        return redirect("/")

    @app.route("/join/<code>", methods=["GET", "POST"])
    def join(code):
        p = db.row("SELECT * FROM people WHERE code=? AND role IN ('crm','sales')", code) if not too_many("join", 30, 900) else None
        if not p: return page("Link used", "<h1>This link has been used</h1><p>Ask the person who sent it for a new one.</p>", 404)
        wrong = ""
        if posted():
            email, pw = f("email").lower(), request.form.get("password", "")
            taken = db.row("SELECT id FROM people WHERE email=?", email)
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(email) > 200: wrong = "Check the email address."
            elif wrong := problem(pw, email): pass
            elif taken and taken["id"] != p["id"]: wrong = "That email already has an account."
            else:
                if not db.run("UPDATE people SET email=?, pw=?, code=NULL WHERE id=? AND code=?", email, generate_password_hash(pw), p["id"], code)[0]: return redirect("/login")
                log_in(db.row("SELECT * FROM people WHERE id=?", p["id"]))
                return redirect("/app")
        work = db.row("SELECT name FROM workspaces WHERE id=?", p["ws"])["name"]
        return page("Join", Markup('<h1>Join {}</h1><p>Hi {}. You will see it as {}.</p>{}<form method="post">{}{}{}<button>Join</button></form>').format(work, p["name"], ROLES[p["role"]], error(wrong), token(),
            field("Work email", "email", "email", f("email") or p["email"] or "", autocomplete="email"), field("Choose a password", "password", "password", note="At least 10 characters", minlength=10, autocomplete="new-password")), 400 if wrong else 200)

    @app.route("/people", methods=["GET", "POST"])
    def people():
        if (stop := need("crm")): return stop
        ws, wrong = g.ws["id"], ""
        if posted():
            what, p = f("what"), db.row("SELECT * FROM people WHERE id=? AND ws=?", f("id"), ws) if f("id").isdigit() else None
            if what == "add":
                if not f("name") or f("role") not in ROLES: wrong = "Give a name and a role."
                elif f("role") == "manager" and not phone(f("phone")): wrong = "Give the project manager's phone number, so someone can call when there is no reply."
                elif db.row("SELECT COUNT(*) n FROM people WHERE ws=?", ws)["n"] >= 100: wrong = "This project already has 100 people."
                else: flow.add_person(ws, f("name")[:60], f("role"), re.sub(r"^tower\s+", "", f("tower"), flags=re.I)[:40] if f("role") == "manager" else "", phone(f("phone")))
            elif p and what == "phone":
                if phone(f("phone")): db.run("UPDATE people SET phone=? WHERE id=?", phone(f("phone")), p["id"])
                else: wrong = "Check the phone number."
            elif p and what == "link" and p["id"] != g.person["id"]:       # the old device or password stops working
                db.run("UPDATE people SET code=?, tgcode=NULL, chat_id=NULL, pw=NULL, step=NULL WHERE id=?", secrets.token_urlsafe(12), p["id"])
            elif p and what == "remove" and p["id"] != g.person["id"]:
                db.run("DELETE FROM messages WHERE person_id=?", p["id"])
                db.run("DELETE FROM people WHERE id=?", p["id"])
            if not wrong: return redirect("/people")
        rows = Markup("")
        for p in db.rows("SELECT * FROM people WHERE ws=? ORDER BY CASE role WHEN 'manager' THEN 1 ELSE 2 END, id", ws):
            role = ROLES.get(p["role"], "No longer used") + (f", Tower {p['tower']}" if p["tower"] else "") + (f", {p['phone']}" if p["phone"] else "")
            if p["code"] and not invite(p): how = Markup("<span>The Telegram link is not ready yet. Open this page again in a minute.</span>")
            elif p["code"]: how = Markup('<span>Send this link to {} only. It works once.</span><code>{}</code><a class="wa" href="https://wa.me/?text={}" target="_blank" rel="noopener">Share on WhatsApp</a>').format(p["name"], invite(p), quote(f"Hi {p['name']}, please open this link to {'get SiteYes messages in Telegram' if p['role'] == 'manager' else 'join SiteYes'} for {g.ws['name']}: {invite(p)}"))
            else: how = Markup("<span>{}</span>").format("Joined on Telegram" if p["chat_id"] else p["email"] or "")
            if p["role"] == "manager" and not p["phone"]:
                how += Markup('<form method="post">{t}<input type="hidden" name="id" value="{i}"><label for="ph{i}">Phone<input id="ph{i}" name="phone" type="tel" maxlength="20" required></label><button class="quiet" name="what" value="phone">Save phone</button></form>').format(t=token(), i=p["id"])
            tools = "" if p["id"] == g.person["id"] else Markup('<form method="post">{t}<input type="hidden" name="id" value="{i}">{l}<button class="quiet" name="what" value="remove">Remove</button></form>').format(
                t=token(), i=p["id"], l="" if p["code"] else Markup('<button class="quiet" name="what" value="link">New link</button>'))
            rows += Markup("<li><b>{}</b><span>{}</span>{}{}</li>").format(p["name"], role, how, tools)
        still = todo(ws, g.person)
        left = Markup('<div class="todo"><b>Still to do</b><ol>{}</ol></div>').format(Markup("").join(Markup('<li>{}</li>').format(t if u.startswith("/") else Markup('<a href="{}">{}</a>').format(u, t)) for t, u in still)) if still else Markup("<p><b>Setup is done.</b></p>")
        options = Markup("").join(Markup('<option value="{}">{}</option>').format(k, v) for k, v in ROLES.items())
        return page("People", Markup('<h1>People on {}</h1>{}<p>SiteYes asks the project manager on Telegram. The CRM team and Sales use this website.</p><ul>{}</ul><h2 id="add">Add a person</h2>{}<form method="post">{}<input type="hidden" name="what" value="add">{}<label for="role">Role<select id="role" name="role">{}</select></label><label for="tower">Tower<small>Only if this project manager handles one tower. Leave empty for all.</small><input id="tower" name="tower" maxlength="40"></label><label for="phone">Project manager’s phone<small>Needed for a project manager. Shown when there is no reply and someone should call.</small><input id="phone" name="phone" type="tel" maxlength="20"></label><button>Add person</button></form><p><a href="/app">Go to your stages</a></p>').format(
            g.ws["name"], left, rows, error(wrong), token(), field("Name", "name", maxlength=60), options), 400 if wrong else 200)

    @app.route("/account", methods=["GET", "POST"])
    def account():
        if (stop := need()): return stop
        wrong = good = ""
        if posted():
            if f("what").startswith("mail_"):
                if g.role != "crm" or not mail.on(): abort(403)
                wrong, good = mail_change(f("what"), f, too_many)
                if wrong: good = ""
                g.ws = db.row("SELECT * FROM workspaces WHERE id=?", g.ws["id"])
            elif f("what") == "cert":
                if g.role != "crm": abort(403)
                if f("cert") in CERT:
                    db.run("UPDATE workspaces SET cert=? WHERE id=?", f("cert"), g.ws["id"])
                    good = "Saved."
            elif too_many("account", 10, 900): wrong = "Too many tries. Please wait 15 minutes."
            elif not check_password_hash(g.person["pw"], request.form.get("password", "")): wrong = "That is not your current password."
            elif f("what") == "password":
                if not (wrong := problem(request.form.get("new", ""), g.person["email"])):
                    db.run("UPDATE people SET pw=? WHERE id=?", generate_password_hash(request.form["new"]), g.person["id"])
                    log_in(db.row("SELECT * FROM people WHERE id=?", g.person["id"]))
                    return redirect("/app")
            elif f("what") == "delete" and g.role == "crm":
                flow.delete_workspace(g.ws["id"])
                session.clear()
                return page("Deleted", "<h1>Your project is deleted</h1><p>Its stages, photos, certificates and people are gone from SiteYes. Daily backups are overwritten within 7 days.</p>")
        p, alerts = g.person, ""
        if p["role"] == "crm" and p["chat_id"]: alerts = Markup("<h2>Alerts on Telegram</h2><p>You get a message when a stage is ready, delayed or blocked, or when someone should call the project manager.</p>")
        elif p["role"] == "crm":
            alerts = Markup('<h2>Alerts on Telegram</h2><p>Get a message when someone should call the project manager. You can answer it with a voice note.</p><p><a href="{}">Turn on alerts in Telegram</a></p>').format(alerts_link(p)) if alerts_link(p) else ""
        now = lambda: field("Current password", "password", "password", autocomplete="current-password")
        remove = Markup('<h2>Delete this project</h2><p>This deletes every stage, photo, certificate and person in {}. It cannot be undone.</p><form method="post">{}<input type="hidden" name="what" value="delete">{}<button class="quiet">Delete project for good</button></form>').format(
            g.ws["name"], token(), Markup('<label for="dp">Current password<input id="dp" name="password" type="password" required autocomplete="current-password"></label>')) if g.role == "crm" else ""
        return page("Account", Markup('<h1>Account</h1>{}{}<p>{}, {}. {}</p><form method="post" action="/logout">{}<button class="quiet">Log out</button></form>{}{}<h2>Change password</h2><form method="post">{}<input type="hidden" name="what" value="password">{}{}<button>Change password</button></form>{}<p><a href="/app">Go to your stages</a></p>').format(
            error(wrong), Markup('<p role="status"><b>{}</b></p>').format(good) if good else "", g.person["name"], ROLES[g.role], g.person["email"], token(), alerts, Markup("{}{}").format(cert_part(), mail_part()) if g.role == "crm" else "", token(), now(), field("New password", "new", "password", note="At least 10 characters", minlength=10, autocomplete="new-password"), remove), 400 if wrong else 200)

    @app.get("/privacy")
    def privacy():
        ai = "The project manager's replies, call notes and the stage's history, but not photos or certificates, are sent to Anthropic's Claude to choose the next step." if os.environ.get("ANTHROPIC_API_KEY") else "Replies are read by fixed rules on our server. They are not sent to an AI company."
        voice = " Voice notes and call recordings are turned into text on our own server and are not sent to another company. SiteYes keeps the text and not the recording. Tell the other person before you record a call." if hear.ready() else f" Voice notes and call recordings are sent to {os.environ.get('SPEECH_NAME', 'Groq')} to turn them into text. SiteYes keeps the text and not the recording. Tell the other person before you record a call." if os.environ.get("SPEECH_KEY") else ""
        post = " If the CRM team turns on email updates, stage details and the project manager's message are sent to the address they chose, through Resend." if mail.on() else ""
        return page("Privacy", Markup("<h1>How SiteYes keeps your data</h1><p>We keep what the product needs: names, roles, work emails, the project manager's phone number, Telegram chat numbers, stages, replies, notes from calls, site photos and certificates. Only people in your project can see them.</p><p>Messages to the project manager go through Telegram. {}{}{}</p><p>We never store buyers' names or bank details, so please keep them out of photos and notes.</p><p>We count which steps projects reach, without names, notes or photos{}. If you send us a comment about SiteYes, the SiteYes team reads it. A CRM team member can delete the whole project from Account. Sample projects are deleted after 14 days.</p><p>This is an early version. Do not rely on it as your only record of a certificate.</p>").format(ai, voice, post, ", and send those counts to PostHog" if os.environ.get("POSTHOG_KEY") else ""))

    @app.route("/admin", methods=["GET", "POST"])
    def admin():
        """For the person who runs the server. Off unless ADMIN_KEY has at least 16 characters."""
        if len(os.environ.get("ADMIN_KEY", "")) < 16: abort(404)
        wrong = ""
        if posted():
            if too_many("admin", 6, 900) or not admin_ok(request.form.get("key")): wrong = "That key is not right, or there were too many tries."
            elif f("what") == "backup": return send_file(backup.full(), as_attachment=True, download_name=f"siteyes-{db.today()}.zip")
            else: return page("Admin", report())
        return page("Admin", Markup('<h1>Admin</h1>{}<form method="post">{}{}<button name="what" value="numbers">Show numbers</button><button class="quiet" name="what" value="backup">Download a full backup</button></form>').format(error(wrong), token(), field("Admin key", "key", "password", autocomplete="off")), 400 if wrong else 200)

def report():
    """Where people stop, sample and real projects apart."""
    out = Markup("<h1>Numbers</h1><p>Each number is how many projects reached that step. Sample use shows interest. Only real projects show that SiteYes works on site.</p>")
    for title, sample in (("Real projects", False), ("Sample projects", True)):
        steps = events.funnel(sample)
        first = steps[0][1]
        out += Markup("<h2>{}</h2><table>{}</table>").format(title, Markup("").join(Markup("<tr><th>{}</th><td>{}{}</td></tr>").format(k, v, f" ({v * 100 // first}%)" if first else "") for k, v in steps))
    notes = db.rows("SELECT at, role, sample, text FROM feedback ORDER BY id DESC LIMIT 100")
    if notes: out += Markup("<h2>What people said</h2><ul>{}</ul>").format(Markup("").join(Markup("<li><b>{}</b><span>{}, {}, {}</span></li>").format(n["text"], ROLES.get(n["role"], n["role"]), "sample" if n["sample"] else "real project", db.nice(n["at"])) for n in notes))
    return out + Markup("<h2>The agent</h2><table>{}</table>").format(Markup("").join(Markup("<tr><th>{}</th><td>{}</td></tr>").format(k, v) for k, v in events.agent().items()))
