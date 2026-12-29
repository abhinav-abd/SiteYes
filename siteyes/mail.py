"""Stage updates by email, in one fixed layout, so a CRM's email filter can rely on it.
Emails wait in the outbox table, so a restart or a bad connection does not lose them. Sent with Resend."""
import json, os, re, secrets, threading, time
import requests
from . import db, events, flow

KINDS = ("READY", "DELAYED", "BLOCKED", "NO REPLY", "CORRECTED")
WAIT = (60, 300, 900, 3600, 14400)      # seconds before each new try
REASON_WAIT = 300                       # a delay without a reason or a start date waits this long for them
line = threading.Lock()

def on(): return bool(os.environ.get("RESEND_KEY"))

def site():
    host = os.environ.get("RAILWAY_PUBLIC_DOMAIN")
    return os.environ.get("PUBLIC_URL", "").rstrip("/") or (f"https://{host}" if host else "")

def one(text):
    """One line, and no | because the subject is split on it."""
    return re.sub(r"\s+", " ", str(text or "")).replace("|", "/").strip()

def day(d): return f"{d[8:10]}-{d[5:7]}-{d[:4]}" if d else ""

def restarts(d): return "Working now" if d == "now" else day(d)

def queue(s, kind, delay=None, message="", note="", wait=False):
    """Put one update in the outbox. Returns its id. Never breaks the step that called it."""
    try:
        w = db.row("SELECT * FROM workspaces WHERE id=?", s["ws"])
        if w["sample"] or not w["crm_email"] or not on(): return None
        d = delay or {}
        tower, stage = flow.title(s)[:-len(s["name"]) - 2], s["name"]
        data = {"Update": kind, "Project": w["name"], "Tower": tower, "Stage": stage, "Old date": day(d.get("old")), "New date": day(d.get("new")), "Work restarts": restarts(d.get("restart")), "Finished on": day(s["finished"]),
                "Reason": flow.causes(d.get("kind")), "Message from site": message or note, "Certificate no": (s["cert_no"] or "Attached, no number given") if kind == "READY" else "", "Photos": len(flow.photos(s)) if kind == "READY" else "",
                "Amount due INR": round(s["amount"] * 10_000_000) or "", "Flats": s["flats"] or "", "Link": f"{site()}/app?stage={s['id']}" if site() else ""}
        after = REASON_WAIT if wait or kind == "DELAYED" and not d.get("kind") else 0
        return db.run("INSERT INTO outbox(ws,stage_id,delay_id,address,subject,data,ref,at,due) VALUES(?,?,?,?,?,?,?,?,?)", s["ws"], s["id"], d.get("id"), w["crm_email"],
                      " | ".join(("SITEYES", kind, one(tower), one(stage))), json.dumps(data), secrets.token_hex(6), db.stamp(), int(time.time()) + after)[1]
    except Exception as e:
        print("Email not queued:", type(e).__name__, flush=True)

def body(o):
    """Every update has the same lines in the same order. An empty value is a dash."""
    data = json.loads(o["data"])
    if o["delay_id"] and (d := db.row("SELECT kind, words, restart FROM delays WHERE id=?", o["delay_id"])):      # he may have given it after we asked
        data["Reason"], data["Work restarts"] = flow.causes(d["kind"]), restarts(d["restart"])
        if d["words"] and d["words"] not in data["Message from site"]: data["Message from site"] += " / " + d["words"]
    data["Reference"] = o["ref"]
    return "\n".join(f"{k}: {one(v) or '-'}" for k, v in data.items())

def post(to, subject, text, ref):
    """One request to Resend. Tests replace this."""
    return requests.post(os.environ.get("RESEND_API", "https://api.resend.com") + "/emails", timeout=20, headers={"Authorization": "Bearer " + os.environ["RESEND_KEY"], "Idempotency-Key": "siteyes-" + ref},
                         json={"from": os.environ.get("MAIL_FROM") or "SiteYes <onboarding@resend.dev>", "to": [to], "subject": subject, "text": text})

def send(to, subject, text, ref):
    """Returns (sent, try again, what went wrong)."""
    try: r = post(to, subject, text, ref)
    except requests.RequestException: return False, True, "The email service could not be reached."
    if r.status_code < 300: return True, False, ""
    if r.status_code == 429 or r.status_code >= 500: return False, True, "The email service is busy or its daily limit is used up."
    if r.status_code == 401: return False, False, "The email key is not right."
    if r.status_code == 403: return False, False, "Until a domain is verified in Resend, it only sends to the address on your Resend account."
    return False, False, "The email service refused this email."

def flush():
    """Send what is due. Safe to call often."""
    if not on() or not line.acquire(blocking=False): return
    try:
        for o in db.rows("SELECT * FROM outbox WHERE sent_at IS NULL AND dead=0 AND due<=? ORDER BY id LIMIT 20", int(time.time())):
            sent, again, why = send(o["address"], o["subject"], body(o), o["ref"])
            if sent:
                db.run("UPDATE outbox SET sent_at=?, error=NULL WHERE id=?", db.stamp(), o["id"])
                events.track(o["ws"], "email_sent")
            else:
                more = again and o["tries"] < len(WAIT)
                db.run("UPDATE outbox SET tries=tries+1, error=?, dead=?, due=? WHERE id=?", why, int(not more), int(time.time()) + (WAIT[o["tries"]] if more else 0), o["id"])
    finally: line.release()

def withdraw(s, sent_id, was):
    """A call note was undone. Drop its email, or correct it if it has already gone."""
    if not sent_id: return
    dropped, _ = db.run("DELETE FROM outbox WHERE id=? AND sent_at IS NULL", sent_id)
    if not dropped and (o := db.row("SELECT ref FROM outbox WHERE id=?", sent_id)): queue(s, "CORRECTED", {"old": was, "new": s["plan"]}, note=f"Please ignore update {o['ref']}")

def send_code(ws, address):
    """Check the address belongs to someone who wants this, before any update goes there."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    name = one(db.row("SELECT name FROM workspaces WHERE id=?", ws)["name"])
    ok, _, why = send(address, "Your SiteYes code", f"Your code is {code}\n\nEnter it in SiteYes to get stage updates for {name} at this address. If you did not ask for this, ignore this email.", secrets.token_hex(6))
    if ok: db.run("UPDATE workspaces SET mail_new=?, mail_code=? WHERE id=?", address, code, ws)
    return why

def example(ws):
    """A test email in the real layout. Returns what went wrong, if anything."""
    w = db.row("SELECT * FROM workspaces WHERE id=?", ws)
    text = body({"delay_id": None, "ref": "test", "data": json.dumps({"Update": "TEST", "Project": w["name"], "Tower": "Tower B", "Stage": "7th floor slab", "Old date": day(db.day(22)), "New date": day(db.day(29)), "Work restarts": day(db.day(24)), "Finished on": "", "Reason": "Drawings",
        "Message from site": "1 week delay, drawings late", "Certificate no": "", "Photos": "", "Amount due INR": 19000000, "Flats": 18, "Link": f"{site()}/app" if site() else ""})})
    return send(w["crm_email"], "SITEYES | TEST | Tower B | 7th floor slab", text, secrets.token_hex(6))[2]
