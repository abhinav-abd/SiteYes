"""Sign-up, login, invites and people. Plain pages that work without JavaScript."""
import hashlib, hmac, os, re, secrets, sqlite3
from pathlib import Path
from urllib.parse import quote
from flask import abort, g, redirect, request, session, send_file
from markupsafe import Markup, escape
from werkzeug.security import check_password_hash, generate_password_hash
from . import backup, checks, db, events, flow, hear, llm, mail, rules, talk

ROLES = {"manager": "Project manager", "crm": "CRM team", "sales": "Sales"}
WEB_ROLES = ("crm", "sales")
NOBODY = generate_password_hash(secrets.token_hex(8))      # so a wrong email takes as long as a wrong password
CSS = """:root{--deep:#0a2a1e;--ink:#0b1f17;--pale:#f3f2ed;--line:#cfcec6;--orange:#ff6b2c}*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--orange);color:var(--ink);font:400 17px/1.45 Archivo,Arial,sans-serif}main{width:min(560px,100% - 32px);margin:5vh auto 40px;background:var(--pale);border-radius:8px;padding:clamp(22px,5vw,42px)}
.logo{font-weight:900;font-stretch:120%;font-size:24px;letter-spacing:-.04em;text-decoration:none;display:inline-block;margin-bottom:26px}.logo svg{display:block;height:1.24em;width:auto;fill:currentColor}.logo .lt{fill:var(--yes,var(--orange));stroke:var(--yes,var(--orange));stroke-width:0}a{color:inherit;text-underline-offset:4px}
h1{font-weight:850;font-stretch:120%;font-size:clamp(28px,6vw,38px);line-height:1;letter-spacing:-.025em;margin:0 0 14px}h2{font-size:20px;font-weight:800;font-stretch:112%;margin:34px 0 10px}p{margin:0 0 14px}
form{display:grid;gap:14px;margin:18px 0}label{display:grid;gap:5px;font-weight:650}label small{font-weight:400;color:#55625b}input,select{font:inherit;border:2px solid var(--ink);background:#fff;border-radius:4px;min-height:52px;padding:0 12px;width:100%}
button{font:750 17px Archivo,sans-serif;min-height:58px;padding:0 20px;border:0;border-radius:4px;background:var(--deep);color:#fff;cursor:pointer}.quiet{background:#dddcd6;color:var(--ink);min-height:44px;font-size:17px}
:focus-visible{outline:3px solid var(--ink);outline-offset:2px}.err{color:#a52d0b;font-weight:650}ul{list-style:none;margin:0;padding:0;border-top:2px solid var(--ink)}li{border-bottom:1px solid var(--line);padding:14px 0;display:grid;gap:6px}
[hidden]{display:none!important}.tb{display:grid;gap:5px}.tel{display:grid;grid-template-columns:86px minmax(0,1fr);gap:8px}.tel input{font-weight:650}li .tb{flex:1 1 100%}
li b{font-weight:700;overflow-wrap:anywhere}li button{overflow-wrap:anywhere;height:auto}h1,h1 small{overflow-wrap:anywhere}.num{white-space:nowrap}li span{color:#55625b}.wa{display:inline-flex;align-items:center;min-height:44px;font-weight:650}.todo{background:#fff;border:1px solid var(--line);border-radius:4px;padding:14px 18px;margin:0 0 18px}.todo ol{margin:6px 0 0;padding-left:20px}.todo li{display:list-item;border:0;padding:4px 0}
li form{display:flex;flex-wrap:wrap;gap:8px;margin:0}code{background:#fff;border:1px solid var(--line);border-radius:4px;padding:9px 11px;font-size:15px;overflow-wrap:anywhere;user-select:all}
table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:9px 0;border-bottom:1px solid var(--line);font-weight:400}td{text-align:right;font-weight:700;font-variant-numeric:tabular-nums}
.hd{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:22px}.hd .logo{margin:0;flex:none}nav{display:flex;gap:16px;font-size:17px;font-weight:650}nav a{min-height:44px;display:flex;align-items:center}nav [aria-current]{text-decoration-thickness:3px}
.sec{border-bottom:1px solid var(--line)}.sec:first-of-type{border-top:2px solid var(--ink)}summary{cursor:pointer;list-style:none;display:grid;grid-template-columns:minmax(0,1fr) 20px;align-items:center;gap:0 10px;min-height:58px;padding:8px 0}h1 small{display:block;margin-top:3px;font-size:17px;font-weight:500;font-stretch:100%;letter-spacing:0;color:#55625b}summary::-webkit-details-marker{display:none}summary b{font-weight:700}summary span{grid-row:2;color:#55625b;font-size:15px;overflow-wrap:anywhere}summary span:empty{display:none}summary::after{content:"+";grid-column:2;grid-row:1;font-size:24px;line-height:1;text-align:center}[open]>summary::after{content:"−"}.sec>*:last-child{margin-bottom:16px}.sec form{margin:4px 0 16px}
li details summary{min-height:44px;padding:0;display:inline-flex;font-weight:650;text-decoration:underline;text-underline-offset:4px}li details summary::after{content:none!important}li details code{display:block;margin:6px 0 10px}li .go{display:flex;flex-wrap:wrap;gap:0 20px;align-items:center}li details form{margin:16px 0}li .go details[open]{flex:1 1 100%}.who{display:flex;justify-content:space-between;align-items:center;gap:12px;margin:0 0 14px}.who form{margin:0;flex:none}.who p{margin:0;overflow-wrap:anywhere}
@media(max-width:345px){.hd{gap:8px}.hd .logo{font-size:15px!important}nav{gap:8px!important}main{padding-inline:12px!important}}@media(max-width:600px){main{width:calc(100% - 16px);margin:8px auto;padding:12px 18px 18px;min-height:calc(100svh - 16px)}.logo{font-size:20px}.hd{margin-bottom:12px}nav{gap:11px;font-size:15px}h1{margin-bottom:10px}p{margin-bottom:10px}form{gap:8px;margin:8px 0}input,select{min-height:44px}button{min-height:50px}label{gap:2px;line-height:1.35}li{padding:10px 0;gap:2px}.todo{padding:10px 14px;margin-bottom:12px}.todo ol{margin-top:2px}.todo li{padding:2px 0}}"""

TEL = Markup('inputmode="tel" autocomplete="off" maxlength="17"')

def tel(pid, label, code="", number="", note="", need=False):
    """Country code and number, side by side. phone.js keeps them tidy while typing."""
    return Markup('<div class="tb"><label for="{i}">{l}{s}</label><div class="tel"><input name="code" type="tel" aria-label="Country code" autocomplete="off" maxlength="5" value="{c}" required><input id="{i}" name="phone" type="tel" {a} placeholder="9820011111" value="{v}"{r}></div></div>').format(
        i=pid, l=label, s=Markup("<small>{}</small>").format(note) if note else "", c=code or "+91", a=TEL, v=number, r=Markup(" required") if need else "")

def script(name):
    """A page's script, asked for by version, so an old copy is never used."""
    return Markup('<script src="/static/{}?v={}"></script>').format(name, hashlib.sha256((Path(__file__).parent / "static" / name).read_bytes()).hexdigest()[:10])

def mark(p):
    """Changes with the password, so a new password logs every other device out."""
    return hashlib.sha256((p["pw"] or "").encode()).hexdigest()[:16]

def nav(here):
    """The same three links at the top of People and Account."""
    return Markup('<nav aria-label="Pages">{}</nav>').format(Markup("").join(Markup('<a href="{}"{}>{}</a>').format(u, Markup(' aria-current="page"') if t == here else "", t) for t, u in (("Stages", "/app"), ("People", "/people"), ("Account", "/account")) if t != "People" or g.role == "crm"))

def fold(title, now, body, show=False):
    """One setting per line, with what it is set to. Tap it to change it."""
    return Markup('<details class="sec" name="sec"{}><summary><b>{}</b><span>{}</span></summary>{}</details>').format(Markup(" open") if show else "", title, now, body)

def page(title, body, status=200, links=""):
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>{escape(title)}, SiteYes</title>'
            f'<link rel="stylesheet" href="/static/font.css"><link rel="icon" href="/static/icon.svg"><link rel="apple-touch-icon" href="/static/icon.png"><style>{CSS}</style></head><body><main><div class="hd"><a class="logo" href="/"><svg viewBox="0 0 423.2 94" role="img" aria-label="SiteYes"><path d="M40.8 93.2Q32.3 93.2 24.9 92.2Q17.5 91.1 11.9 88.5Q6.3 86 3.2 81.5Q0 76.9 0 70Q0 69.8 0 69.4Q0 69.1 0.1 68.7H23.6Q23.5 69.1 23.5 69.4Q23.5 69.8 23.5 70.1Q23.5 73.1 25.3 74.7Q27.2 76.3 30.6 76.8Q34 77.4 38.4 77.4Q40.2 77.4 42.1 77.3Q44 77.3 45.8 77Q47.6 76.8 49 76.3Q50.5 75.8 51.4 74.9Q52.3 74.1 52.3 72.8Q52.3 71 50.1 70Q48 68.9 44.3 68.3Q40.7 67.7 36.1 67.2Q31.6 66.7 26.8 65.8Q21.9 65 17.4 63.5Q12.9 62.1 9.2 59.6Q5.5 57.1 3.4 53.3Q1.3 49.5 1.3 44Q1.3 38 4.3 33.8Q7.3 29.6 12.5 27Q17.7 24.4 24.4 23.2Q31.1 22 38.4 22Q45.9 22 52.4 23.2Q59 24.3 64.1 26.9Q69.1 29.4 72 33.4Q74.9 37.5 74.9 43.2V44.4H51.6V44Q51.6 42 50.4 40.5Q49.2 38.9 46.5 38Q43.8 37 39.4 37Q34.9 37 31.9 37.6Q29 38.2 27.5 39.2Q26.1 40.3 26.1 41.5Q26.1 43.3 28.2 44.4Q30.4 45.4 34 46Q37.7 46.6 42.2 47.1Q46.7 47.7 51.6 48.5Q56.5 49.2 61 50.6Q65.5 51.9 69.2 54.3Q72.8 56.7 75 60.3Q77.1 63.9 77.1 69.2Q77.1 77.7 72.3 83Q67.6 88.3 59.4 90.8Q51.2 93.2 40.8 93.2ZM82.1 92V39.2H104V92ZM139.1 93.2Q132.3 93.2 127.3 91.8Q122.3 90.5 119.6 86.9Q116.9 83.4 116.9 76.9V53.2H107V39.2H117.8L122.1 23.2H138.8V39.2H153.1V53.2H138.8V71.4Q138.8 75.2 140.4 77.2Q142.1 79.2 146.9 79.2H153.1V91.3Q151.7 91.8 149 92.3Q146.4 92.7 143.7 93Q141 93.2 139.1 93.2ZM191.2 93.2Q180.3 93.2 172 90.3Q163.8 87.4 159.2 81.2Q154.7 75.1 154.7 65.6Q154.7 56.3 159.2 50.2Q163.7 44 171.7 41Q179.6 38 190.2 38Q201.2 38 209.1 40.9Q217.1 43.8 221.4 49.9Q225.7 56 225.7 65.6V69.3H177.4Q177.6 73 179.1 75.5Q180.7 78 183.8 79.3Q186.8 80.5 191.3 80.5Q194.2 80.5 196.5 79.9Q198.7 79.3 200.2 78.2Q201.7 77.2 202.5 75.9Q203.2 74.6 203.2 73.1H225.6Q225.6 78.1 223 81.8Q220.4 85.6 215.7 88.1Q211 90.6 204.7 91.9Q198.5 93.2 191.2 93.2ZM177.5 59.3H202.5Q202.5 57.5 201.7 56Q201 54.4 199.5 53.2Q198 52.1 195.9 51.4Q193.8 50.7 191.1 50.7Q186.9 50.7 184.1 51.8Q181.3 53 179.6 54.9Q178 56.9 177.5 59.3Z"/><g class="lt"><path d="M77.0 29.6h32.0v2.100q0 2.500-2.500 2.500h-27.0q-2.500 0-2.500-2.500z M79.7 27.8q0-12 8.500-15.800v9.400h2.200v-11.300h5.200v11.300h2.200v-9.400q8.500 3.800 8.500 15.800z"/><path d="M234.9 29.5L263.9 60.5L300.9 7.0M263.9 54.5V92" fill="none" stroke-width="21.5"/><path d="M321.9 93.2Q311 93.2 302.7 90.3Q294.5 87.4 290 81.2Q285.4 75.1 285.4 65.6Q285.4 56.3 289.9 50.2Q294.4 44 302.4 41Q310.4 38 320.9 38Q331.9 38 339.9 40.9Q347.8 43.8 352.1 49.9Q356.4 56 356.4 65.6V69.3H308.1Q308.3 73 309.8 75.5Q311.4 78 314.5 79.3Q317.6 80.5 322 80.5Q324.9 80.5 327.2 79.9Q329.4 79.3 330.9 78.2Q332.5 77.2 333.2 75.9Q333.9 74.6 333.9 73.1H356.4Q356.4 78.1 353.7 81.8Q351.1 85.6 346.4 88.1Q341.7 90.6 335.4 91.9Q329.2 93.2 321.9 93.2ZM308.2 59.3H333.2Q333.2 57.5 332.5 56Q331.7 54.4 330.2 53.2Q328.8 52.1 326.6 51.4Q324.5 50.7 321.8 50.7Q317.7 50.7 314.8 51.8Q312 53 310.3 54.9Q308.7 56.9 308.2 59.3ZM389.5 93.2Q383.7 93.2 378 92.2Q372.3 91.3 367.5 89.3Q362.8 87.4 359.9 84.2Q357 81 357 76.5Q357 76.2 357 75.9Q357 75.5 357.1 75.1H379.3Q379.2 75.5 379.2 75.8Q379.2 76 379.2 76.2Q379.3 77.9 380.7 79.1Q382.1 80.2 384.4 80.7Q386.7 81.3 389.5 81.3Q391.4 81.3 394 81.1Q396.6 80.9 398.6 80.1Q400.6 79.3 400.6 77.4Q400.6 75.5 397.7 74.8Q394.8 74 390.2 73.6Q385.6 73.1 380.5 72.5Q376.4 71.9 372.5 70.8Q368.6 69.8 365.5 68Q362.3 66.1 360.4 63.2Q358.5 60.3 358.5 55.9Q358.5 50.7 361.1 47.2Q363.7 43.8 368.1 41.7Q372.6 39.7 378.3 38.8Q384 38 390.3 38Q395.6 38 401 38.8Q406.4 39.6 410.8 41.4Q415.2 43.2 417.9 46.1Q420.5 49.1 420.5 53.3Q420.5 53.6 420.5 54Q420.5 54.5 420.4 54.7H398.4V53.9Q398.4 52.5 397.1 51.7Q395.8 50.8 393.9 50.3Q392 49.9 390 49.9Q389.1 49.9 387.5 50Q385.8 50 384.1 50.3Q382.5 50.6 381.3 51.3Q380.1 52 380.1 53.3Q380.1 54.8 382.3 55.5Q384.5 56.2 388.1 56.5Q391.7 56.8 395.9 57.2Q400.4 57.7 405 58.5Q409.6 59.3 413.5 61.1Q417.5 62.9 419.8 66.1Q422.2 69.3 422.2 74.5Q422.2 79.9 419.6 83.6Q416.9 87.2 412.4 89.3Q407.8 91.4 401.9 92.3Q396 93.2 389.5 93.2Z"/></g></svg></a>{links}</div>{body}</main></body></html>'), status

def token():
    session.setdefault("csrf", secrets.token_hex(16))
    return Markup('<input type="hidden" name="csrf" value="{}">').format(session["csrf"])

def field(label, name, kind="text", value="", note="", **more):
    extra = Markup(" ").join(Markup('{}="{}"').format(k.replace("_", "-"), v) for k, v in more.items())
    return Markup('<label for="{n}">{l}{s}<input id="{n}" name="{n}" type="{k}" value="{v}" required {e}></label>').format(n=name, l=label, k=kind, v=value, e=extra, s=Markup("<small>{}</small>").format(note) if note else "")

def error(text): return Markup('<p class="err" role="alert">{}</p>').format(text) if text else ""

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
    bare = sorted({s["tower"] for s in db.rows("SELECT * FROM stages WHERE ws=? AND status<>'raised'", ws) if not talk.contact(s)}) if pms else []
    if bare: out.append((f"Add {flow.title({'tower': bare[0], 'name': ''})[:-2]}’s project manager", "/people#add"))
    out += [(f"Send {p['name']} the Telegram link", "/people") for p in pms if not p["chat_id"]]
    out += [(f"Add {p['name']}’s phone number, for when there is no reply", "/people") for p in pms if not p["phone"]]
    out += [(f"Check {p['name']}’s phone number", "/people") for p in pms if p["phone"] and not checks.phone_ok(p["phone"])]
    if not me["chat_id"] and alerts_link(me): out.append(("Turn on your own alerts in Telegram", alerts_link(me)))
    return out

def mail_part():
    """Where the CRM team turns on stage updates by email."""
    if not mail.on(): return ""
    w, act = g.ws, lambda what, words, more="", quiet=True: Markup('<form method="post">{}<input type="hidden" name="what" value="{}">{}<button{}>{}</button></form>').format(token(), what, more, Markup(' class="quiet"') if quiet else "", words)
    out = Markup("<p>SiteYes sends one email when a stage is ready, delayed or blocked, or when nobody replied for a day. Every email has the same layout, so your CRM can filter it.</p>")
    if w["crm_email"]:
        last = db.row("SELECT * FROM outbox WHERE ws=? AND (sent_at IS NOT NULL OR error IS NOT NULL) ORDER BY id DESC LIMIT 1", w["id"])
        out += Markup("<p>On for <b>{}</b>.{}</p>").format(w["crm_email"], "" if not last else f" Last sent {db.nice(last['sent_at'])}, {last['sent_at'][11:]}." if last["sent_at"] else f" The last email was not sent. {last['error']}")
        out += act("mail_test", "Send a test email", quiet=False) + act("mail_off", "Turn off")
    if w["mail_new"]: return out + Markup("<p>We sent a 6 digit code to <b>{}</b>.</p>").format(w["mail_new"]) + act("mail_code", "Turn on email updates", field("Code", "code", inputmode="numeric", maxlength=6, pattern="[0-9]{6}", title="The 6 digits from the email"), False) + act("mail_stop", "Use another address")
    return out + act("mail_new", "Send me a code", field("Change the email address" if w["crm_email"] else "CRM team’s email address", "address", "email", maxlength=120), bool(w["crm_email"]))

def mail_change(what, f, too_many):
    """Returns (what went wrong, what went right)."""
    ws = g.ws["id"]
    if what in ("mail_new", "mail_test") and too_many("mail", 6, 3600): return "Too many emails this hour. Please try later.", ""
    if what == "mail_new":
        try: to = checks.email(f("address"))
        except flow.Refused as no: return str(no), ""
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
    return Markup('<form method="post">{}<input type="hidden" name="what" value="cert"><label for="cert">For each stage<select id="cert" name="cert">{}</select></label><button class="quiet">Save</button></form>').format(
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
            try:
                if too_many("signup", 60, 3600): raise flow.Refused("Too many sign-ups from this network. Please try again in an hour.")
                name, project, email = checks.person(f("name")), checks.project(f("project")), checks.email(f("email"))
                pw = checks.password(request.form.get("password", ""), email)
                if db.row("SELECT 1 FROM people WHERE email=?", email): raise flow.Refused("That email already has an account. Log in instead.")
                ws = flow.new_workspace(project)
                _, pid = db.run("INSERT INTO people(ws,name,role,email,pw) VALUES(?,?,'crm',?,?)", ws, name, email, generate_password_hash(pw))
                log_in(db.row("SELECT * FROM people WHERE id=?", pid))
                return redirect("/people")
            except flow.Refused as no: wrong = str(no)
        return page("Sign up", Markup('<h1>Start your project</h1><p>You join as the CRM team.</p>{}<form method="post">{}{}{}{}{}<button>Create project</button></form><p><a href="/login">I have an account</a></p><p>By signing up you agree to how we <a href="/privacy">keep your data</a>.</p>').format(
            error(wrong), token(), field("Your name", "name", value=f("name"), minlength=2, maxlength=60, autocomplete="name"), field("Project name", "project", value=f("project"), minlength=2, maxlength=80),
            field("Work email", "email", "email", f("email"), maxlength=200, autocomplete="email"), field("Password", "password", "password", note="At least 10 characters", minlength=10, maxlength=200, autocomplete="new-password")), 400 if wrong else 200)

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
            try:
                email = checks.email(f("email")); pw = checks.password(request.form.get("password", ""), email)
                taken = db.row("SELECT id FROM people WHERE email=?", email)
                if taken and taken["id"] != p["id"]: raise flow.Refused("That email already has an account.")
                if not db.run("UPDATE people SET email=?, pw=?, code=NULL WHERE id=? AND code=?", email, generate_password_hash(pw), p["id"], code)[0]: return redirect("/login")
                log_in(db.row("SELECT * FROM people WHERE id=?", p["id"]))
                return redirect("/app")
            except flow.Refused as no: wrong = str(no)
        work = db.row("SELECT name FROM workspaces WHERE id=?", p["ws"])["name"]
        return page("Join", Markup('<h1>Join {}</h1><p>Hi {}. You will see it as {}.</p>{}<form method="post">{}{}{}<button>Join</button></form>').format(work, p["name"], ROLES[p["role"]], error(wrong), token(),
            field("Work email", "email", "email", f("email") or p["email"] or "", maxlength=200, autocomplete="email"), field("Choose a password", "password", "password", note="At least 10 characters", minlength=10, maxlength=200, autocomplete="new-password")), 400 if wrong else 200)

    @app.route("/people", methods=["GET", "POST"])
    def people():
        if (stop := need("crm")): return stop
        ws, wrong, fix = g.ws["id"], "", None       # fix is the person whose phone number was wrong
        if posted():
            what, p = f("what"), db.row("SELECT * FROM people WHERE id=? AND ws=?", f("id"), ws) if f("id").isdigit() else None
            if what == "add":
                try:
                    name, role = checks.person(f("name")), f("role")
                    if role not in ROLES: raise flow.Refused("Choose a role.")
                    tower = checks.tower(f("tower")) if role == "manager" and f("tower") else ""
                    if role == "manager" and not f("phone"): raise flow.Refused("Give the project manager's phone number, so someone can call when there is no reply.")
                    number = checks.phone_with(f("code"), f("phone")) if f("phone") else ""
                    if db.row("SELECT 1 FROM people WHERE ws=? AND role=? AND lower(name)=lower(?) AND lower(tower)=lower(?) AND phone=?", ws, role, name, tower, number): raise flow.Refused(f"{name} is already on this project.")
                    if db.row("SELECT COUNT(*) n FROM people WHERE ws=?", ws)["n"] >= 100: raise flow.Refused("This project already has 100 people.")
                    flow.add_person(ws, name, role, tower, number)
                except flow.Refused as no: wrong = str(no)
            elif p and what == "phone":
                try: db.run("UPDATE people SET phone=? WHERE id=?", checks.phone_with(f("code"), f("phone")), p["id"])
                except flow.Refused as no: wrong, fix = str(no), p["id"]
            elif p and what == "tower" and p["role"] == "manager":
                try:
                    tower = checks.tower(f("tower")) if f("tower") else ""
                    if tower.lower() != p["tower"].lower():
                        db.run("UPDATE people SET tower=?, step=NULL, stage_id=NULL, run=NULL WHERE id=?", tower, p["id"])
                        if p["chat_id"]: talk.tell(p, f"Hi {p['name']}. You are now the contact for {'Tower ' + tower if tower else 'all towers'} in {g.ws['name']}" + (f", and no longer for Tower {p['tower']}." if p["tower"] and tower else "."))
                except flow.Refused as no: wrong, fix = str(no), p["id"]
            elif p and what == "link" and p["id"] != g.person["id"]:       # the old device or password stops working
                db.run("UPDATE people SET code=?, tgcode=NULL, chat_id=NULL, pw=NULL, step=NULL WHERE id=?", secrets.token_urlsafe(12), p["id"])
            elif p and what == "remove" and p["id"] != g.person["id"]:
                if p["role"] == "manager" and p["chat_id"]: talk.tell(p, f"You are no longer the contact for {g.ws['name']}, so you can ignore any open question about it.")
                flow.remove_person(p)
            if not wrong: return redirect("/people")
        rows = Markup("")
        for p in db.rows("SELECT * FROM people WHERE ws=? ORDER BY CASE role WHEN 'manager' THEN 1 ELSE 2 END, id", ws):
            role = ROLES.get(p["role"], "No longer used") + (f", Tower {p['tower']}" if p["tower"] else "") + (Markup(', <span class="num">{}</span>').format(p["phone"]) if p["phone"] else "")
            if p["code"] and not invite(p): how = Markup("<span>The Telegram link is not ready yet. Open this page again in a minute.</span>")
            elif p["code"]: how = Markup('<a class="wa" href="https://wa.me/?text={}" target="_blank" rel="noopener">Send the link on WhatsApp</a>').format(quote(f"Hi {p['name']}, please open this link to {'get SiteYes messages in Telegram' if p['role'] == 'manager' else 'join SiteYes'} for {g.ws['name']}: {invite(p)}"))
            else: how = Markup("<span>{}</span>").format("Joined on Telegram" if p["chat_id"] else p["email"] or "")
            if p["role"] == "manager" and not checks.phone_ok(p["phone"]):
                how += Markup('<form method="post">{t}<input type="hidden" name="id" value="{i}">{b}<button class="quiet" name="what" value="phone">Save phone</button></form>{e}').format(
                    t=token(), i=p["id"], b=tel(f"ph{p['id']}", "This phone number looks wrong. Type it again" if p["phone"] else "Phone", f("code") if fix == p["id"] else "", f("phone") if fix == p["id"] else "", need=True), e=error(wrong) if fix == p["id"] else "")
            waits = sum((talk.contact(s) or {}).get("id") == p["id"] for s in db.rows("SELECT * FROM stages WHERE ws=? AND status='manager'", ws)) if p["role"] == "manager" else 0
            number = Markup('<form method="post">{t}<input type="hidden" name="id" value="{i}">{b}<button class="quiet" name="what" value="phone">Save phone</button></form>').format(t=token(), i=p["id"], b=tel(f"ph{p['id']}", "Change the phone number", "", "", need=True)) if p["role"] == "manager" and checks.phone_ok(p["phone"]) else ""
            if p["role"] == "manager": number += Markup('<form method="post">{t}<input type="hidden" name="id" value="{i}"><label for="tw{i}">Change the tower<small>Leave empty for all towers.</small><input id="tw{i}" name="tower" maxlength="40" value="{w}"></label><button class="quiet" name="what" value="tower">Save tower</button></form>').format(t=token(), i=p["id"], w=p["tower"])
            tools = "" if p["id"] == g.person["id"] else Markup('<details><summary>More</summary>{c}{u}<form method="post">{t}<input type="hidden" name="id" value="{i}">{l}</form><details><summary>Remove {n}</summary><form method="post">{t}<input type="hidden" name="id" value="{i}"><p>{w}{h}This cannot be undone.</p><button class="quiet" name="what" value="remove">Yes, remove {n}</button></form></details></details>').format(
                t=token(), i=p["id"], n=p["name"], u=number, h="Past answers stay in History. " if p["role"] == "manager" else "", w=f"{waits} question{'s' if waits > 1 else ''} still wait{'' if waits > 1 else 's'} for {p['name']}. " if waits else "", c=Markup("<span>Or copy this link. It works once, so send it to {} only.</span><code>{}</code>").format(p["name"], invite(p)) if p["code"] and invite(p) else "", l="" if p["code"] else Markup('<button class="quiet" name="what" value="link">New link</button>'))
            rows += Markup("<li><b>{}</b><span>{}</span><div class=\"go\">{}{}</div></li>").format(p["name"], role, how, tools)
        still = todo(ws, g.person)
        here = [(t, u) for t, u in still if still[0][0] != "Add your project manager" and not t.startswith("Send ")]       # the page itself already shows the first steps
        left = Markup("").join(Markup('<p class="todo">{}</p>').format(t if u.startswith("/") else Markup('<a href="{}">{}</a>').format(u, t)) for t, u in here) if still else Markup("<p><b>Setup is done.</b></p>")
        kept = lambda name: f(name) if wrong and not fix else ""       # what was typed stays when something needs fixing
        options = Markup("").join(Markup('<option value="{}"{}>{}</option>').format(k, Markup(" selected") if k == kept("role") else "", v) for k, v in ROLES.items())
        add = Markup('{}<form method="post" action="/people#add">{}<input type="hidden" name="what" value="add">{}<label for="role">Role<select id="role" name="role">{}</select></label><label for="tower" data-pm>Tower<small>Leave empty for all towers.</small><input id="tower" name="tower" maxlength="40" placeholder="B" value="{}"></label><div data-pm>{}</div><button>Add person</button></form>').format(
            error(wrong) if not fix else "", token(), field("Name", "name", value=kept("name"), minlength=2, maxlength=60), options, kept("tower"), tel("phone", "Project manager’s phone", kept("code"), kept("phone"), "Not in India? Change +91."))
        managers = db.row("SELECT 1 FROM people WHERE ws=? AND role='manager'", ws)
        start = not managers or bool(wrong and not fix)
        return page("People", Markup('<h1>People<small>{}</small></h1>{}<ul>{}</ul><div id="add">{}</div>{}').format(g.ws["name"], left, rows, fold("Add a person" if managers else "Add your project manager", "Project manager, CRM team or Sales" if managers else "SiteYes asks them on Telegram", add, start), script("phone.js")), 400 if wrong else 200, nav("People"))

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
                    done = 0
                    for s in db.rows("SELECT * FROM stages WHERE ws=? AND status='manager' AND done_on IS NOT NULL", g.ws["id"]):       # these may have everything now
                        if (pm := talk.contact(s)) and not rules.missing(len(flow.photos(s)), flow.cert_ok(s)): done += talk.settle(pm, s["id"]) == "ready"
                    good = "Saved." + (f" {done} stage{'s are' if done > 1 else ' is'} now ready for demand." if done else "")
            elif too_many("account", 10, 900): wrong = "Too many tries. Please wait 15 minutes."
            elif not check_password_hash(g.person["pw"], request.form.get("password", "")): wrong = "That is not your current password."
            elif f("what") == "password":
                try:
                    db.run("UPDATE people SET pw=? WHERE id=?", generate_password_hash(checks.password(request.form.get("new", ""), g.person["email"])), g.person["id"])
                    log_in(db.row("SELECT * FROM people WHERE id=?", g.person["id"]))
                    return redirect("/app")
                except flow.Refused as no: wrong = str(no)
            elif f("what") == "delete" and g.role == "crm":
                flow.delete_workspace(g.ws["id"])
                session.clear()
                return page("Deleted", "<h1>Your project is deleted</h1><p>Its stages, photos, certificates and people are gone from SiteYes. Daily backups are overwritten within 7 days.</p>")
        p, what = g.person, f("what") if wrong or good else ""
        now = lambda n: Markup('<label for="{0}">Current password<input id="{0}" name="password" type="password" required autocomplete="current-password"></label>').format(n)
        said = error(wrong) if wrong else Markup('<p role="status"><b>{}</b></p>').format(good) if good else ""
        here = lambda kind: said if what.startswith(kind) else ""       # the answer shows where the person was working
        parts = Markup("")
        if p["role"] == "crm" and (p["chat_id"] or alerts_link(p)):
            parts += fold("Alerts on Telegram", "On" if p["chat_id"] else "Off", Markup("<p>You get a message when a stage is ready, delayed or blocked, or when someone should call the project manager.{}</p>").format("" if p["chat_id"] else " You can answer it with a voice note.") + ("" if p["chat_id"] else Markup('<p><a href="{}">Turn on alerts in Telegram</a></p>').format(alerts_link(p))))
        if g.role == "crm":
            parts += fold("Architect’s certificate", CERT[flow.cert_rule(g.ws["id"])], here("cert") + cert_part(), what == "cert")
            if mail.on(): parts += fold("Stage updates by email", f"On for {g.ws['crm_email']}" if g.ws["crm_email"] else "Waiting for the code" if g.ws["mail_new"] else "Off", here("mail_") + mail_part(), what.startswith("mail_") or bool(g.ws["mail_new"]))
        parts += fold("Change password", "", Markup('{}<form method="post">{}<input type="hidden" name="what" value="password">{}{}<button>Change password</button></form>').format(here("password"), token(), now("cp"), field("New password", "new", "password", note="At least 10 characters", minlength=10, autocomplete="new-password")), what == "password")
        if g.role == "crm": parts += fold("Delete this project", "", Markup('{}<p>This deletes every stage, photo, certificate and person in {}. It cannot be undone.</p><form method="post">{}<input type="hidden" name="what" value="delete">{}<button class="quiet">Delete project for good</button></form>').format(here("delete"), g.ws["name"], token(), now("dp")), what == "delete")
        return page("Account", Markup('<h1>Account</h1><div class="who"><p><b>{}</b>, {}<br>{}</p><form method="post" action="/logout">{}<button class="quiet">Log out</button></form></div>{}').format(p["name"], ROLES[g.role], p["email"], token(), parts), 400 if wrong else 200, nav("Account"))

    @app.get("/privacy")
    def privacy():
        ai = f"The project manager's replies, call notes and the stage's history, but not photos or certificates, are sent to {llm.name()} to choose the next step." if llm.name() else "Replies are read by fixed rules on our server. They are not sent to an AI company."
        voice = " Voice notes and call recordings are turned into text on our own server and are not sent to another company. SiteYes keeps the text and not the recording. Tell the other person before you record a call." if hear.ready() else f" Voice notes and call recordings are sent to {os.environ.get('SPEECH_NAME', 'Groq')} to turn them into text. SiteYes keeps the text and not the recording. Tell the other person before you record a call." if os.environ.get("SPEECH_KEY") else ""
        post = " If the CRM team turns on email updates, stage details and the project manager's message are sent to the address they chose, through Resend." if mail.on() else ""
        return page("Privacy", Markup("<h1>How SiteYes keeps your data</h1><p>We keep what the product needs: names, roles, work emails, the project manager's phone number, Telegram chat numbers, stages, replies, notes from calls, site photos and certificates. Only people in your project can see them.</p><p>Messages to the project manager go through Telegram. {}{}{}</p><p>We never store buyers' names or bank details, so please keep them out of photos and notes.</p><p>We count which steps projects reach, without names, notes or photos{}. If you send us a comment about SiteYes, the SiteYes team reads it. When you remove a project manager, we delete the phone number and Telegram chat. The answers stay in the history of each stage, with the name. A CRM team member can delete the whole project from Account. Sample projects are deleted after 14 days.</p><p>This is an early version. Do not rely on it as your only record of a certificate.</p>").format(ai, voice, post, ", and send those counts to PostHog" if os.environ.get("POSTHOG_KEY") else ""))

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
