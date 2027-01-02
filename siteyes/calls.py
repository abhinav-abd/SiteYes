"""Calls with the project manager. SiteYes cannot listen to a call: Telegram and phone calls are private.
After the call, someone from the CRM team types what was said, or sends a voice note. The agent writes the summary and updates the stage."""
import json, os, subprocess, sys, threading
from pathlib import Path
import requests
from . import agent, checks, daily, db, events, flow, hear, llm, mail, rules, talk
from .flow import Refused, act, title

AUDIO = {"ogg", "oga", "mp3", "m4a", "mp4", "wav", "webm", "aac", "flac", "opus", "amr", "3gp"}
OPEN = ("planned", "draft", "manager", "blocked")
ACTIONS = {"move_date": "He gave a new finish date. Needs date, and why: his reason, if he gave one.", "blocked": "Something is stopping the work and there is no new date. Needs why.",
           "will_send": "He says the work is finished, or will send photos or the certificate.", "none": "Nothing on the stage changes."}
SYSTEM = f"""A person from a builder's CRM team called the project manager about one construction stage. You get their notes, or a transcript that may be in Hindi, Marathi or English with mistakes.
Call log_call once. summary: at most 2 short plain English sentences with only what was said: status, date, reason, who does what next. Never add or guess anything.
action, about this stage only:
{chr(10).join(f'- {k}: {v}' for k, v in ACTIONS.items())}
"kal" is tomorrow for future work. Dates are YYYY-MM-DD. date is the day the work finishes, not the day it resumes. If two dates are given for this stage, use the last one agreed. {agent.DATA}"""
TOOL = {"name": "log_call", "description": "Record the call.", "input_schema": {"type": "object", "properties": {"summary": {"type": "string"},
    "action": {"type": "string", "enum": list(ACTIONS)}, "date": {"type": "string"}, "why": {"type": "string"}}, "required": ["summary", "action"]}}

one = threading.Lock()       # one recording at a time, so a few together cannot fill the server's memory

def can_hear(): return hear.ready() or bool(os.environ.get("SPEECH_KEY"))

def listen(data):
    """Our own speech-to-text. The process gets the recording and no keys."""
    if not one.acquire(timeout=20): raise Refused("I am busy with another recording. Please try again in a minute, or type it.")
    try:
        r = subprocess.run([sys.executable, "-m", "siteyes.hear"], input=data, capture_output=True, timeout=50, cwd=Path(__file__).parent.parent,
                           env={k: v for k, v in os.environ.items() if k in ("PATH", "TINYASR_DIR", "LD_LIBRARY_PATH")})
        out = json.loads(r.stdout)
    except (subprocess.TimeoutExpired, ValueError) as e: out = {"error": type(e).__name__}
    finally: one.release()
    if out.get("error") == "too long": raise Refused("That recording is over 5 minutes. Please send the important part, or type it.")
    if "text" not in out:
        print("Could not hear a recording:", out.get("error"), flush=True)
        raise Refused("I could not turn that recording into text. Please type what was said.")
    return out["text"]

def transcribe(data, name):
    """Turns a recording into text: here with TinyASR, or without it by any service that has an OpenAI-style address. The recording itself is never saved."""
    if not can_hear(): raise Refused("Voice is not set up yet. Please type what was said.")
    if name.rsplit(".", 1)[-1].lower() not in AUDIO: raise Refused("Please send a voice note or an audio file.")
    if hear.ready(): words = listen(data)
    else: words = online(data, name)
    if len(words) < 3: raise Refused("I could not hear any words. Please type what was said.")
    return words

def online(data, name):
    try:
        r = requests.post(os.environ.get("SPEECH_URL", "https://api.groq.com/openai/v1").rstrip("/") + "/audio/transcriptions", timeout=50, headers={"Authorization": "Bearer " + os.environ["SPEECH_KEY"]},
                          files={"file": (name.replace(".oga", ".ogg"), data)}, data={"model": os.environ.get("SPEECH_MODEL", "whisper-large-v3"), "response_format": "json"})
        r.raise_for_status()
        return str(r.json().get("text") or "").strip()
    except (requests.RequestException, ValueError) as e:
        print("Speech service failed:", type(e).__name__, flush=True)
        raise Refused("I could not turn that recording into text. Please type what was said.")

def check(c):
    if not isinstance(c, dict) or c.get("action") not in ACTIONS: raise agent.Unusable("action is not on the list")
    c = {k: str(c.get(k) or "").strip()[:400] for k in ("summary", "action", "date", "why")}
    if not c["summary"]: raise agent.Unusable("summary is missing")
    if c["action"] == "move_date": agent.day_ahead(c["date"])
    if c["action"] == "blocked" and not c["why"]: raise agent.Unusable("why is missing")
    return c

def by_rules(s, words):
    kind, when = rules.read(words)
    c = {"summary": words if len(words) <= 280 else words[:277] + "...", "action": {"finished": "will_send", "blocked": "blocked"}.get(kind, "none"), "why": words[:200]}
    if kind == "later" and when and when >= db.today(): c = agent.plus(s, {**c, "action": "move_date", "date": when.isoformat()}, words)
    return c

def understand(s, words):
    if agent.allowed(s["ws"]):
        about = json.dumps({"today": db.today().strftime("%Y-%m-%d, %A"), "stage": title(s), "planned": s["plan"], "call": words}, ensure_ascii=False)
        try: return check(agent.call([{"role": "user", "content": f"<stage>{about}</stage>"}], SYSTEM, TOOL)), "ai"
        except llm.Busy: pass
        except (agent.Unusable, requests.RequestException, StopIteration, KeyError, ValueError) as e:
            events.track(s["ws"], "agent_failed", why="refused" if isinstance(e, agent.Unusable) else type(e).__name__)
    return by_rules(s, words), "rules"

KEPT = ("status", "plan", "ask_on", "due", "locked", "blocked", "question", "note", "finished", "cert_no", "cert_file", "sent_back", "quiet_since", "alerted", "reminded", "done_on", "ask_key", "round")
def picture(s): return {k: s[k] for k in KEPT}

def last(sid): return db.row("SELECT * FROM calls WHERE stage_id=? ORDER BY id DESC LIMIT 1", sid)

def can_undo(s, c):
    """Only while nothing else has happened on the stage since the call."""
    return bool(c and c["undo"]) and json.loads(c["undo"])["now"] == picture(s)

def undo(s, who, only=None, quiet=False):
    c = last(s["id"])
    if only and c and c["who"] != only: raise Refused(f"{c['who']} logged a call after yours, so yours cannot be undone now. Log a new call to correct it." if db.row("SELECT 1 FROM calls WHERE stage_id=? AND who=?", s["id"], only) else "Only the CRM team can undo someone else's note.")
    if not can_undo(s, c): raise Refused("This stage has changed since that call, so it cannot be undone.")
    old = json.loads(c["undo"])
    db.run(f"UPDATE stages SET {','.join(k + '=?' for k in KEPT)} WHERE id=?", *old["was"].values(), s["id"])
    db.run("DELETE FROM delays WHERE stage_id=? AND id>?", s["id"], old["delay"])
    db.run("DELETE FROM calls WHERE id=?", c["id"])
    flow.log(s["ws"], s["id"], who, "call undone", c["summary"])
    was = s["plan"]
    s, p = flow.stage(s["ws"], s["id"]), talk.contact(s)
    mail.withdraw(s, old.get("mail"), was)
    if p and not quiet: talk.tell(p, f"{who} took back the note about {title(s)}. The planned date is {db.nice(s['plan'])}.", s)
    return s

def log(s, who, words, voice=False, quiet=False):
    """Save the call, update the stage and tell the project manager what was noted. Returns (stage, summary)."""
    words = (words or "").strip()[:8000]
    if not checks.has_words(words): raise Refused("Type what was said on the call.")
    if s["status"] not in OPEN: raise Refused("This stage has already moved on.")
    c, by = understand(s, words)
    ws, sid, was, delay = s["ws"], s["id"], picture(s), (flow.last_delay(s["id"]) or {"id": 0})["id"]
    _, call = db.run("INSERT INTO calls(ws,stage_id,at,who,words,summary,voice) VALUES(?,?,?,?,?,?,?)", ws, sid, db.stamp(), who, words, c["summary"], int(voice))
    flow.log(ws, sid, who, "call", c["summary"])
    events.track(ws, "call_logged", action=c["action"], by=by)
    known = flow.cause(words) or ("other" if by == "ai" and c["why"] else None)
    if c["action"] == "move_date": s = act(ws, sid, "siteyes", "delay", plan=c["date"], words=c["why"] if known else "", kind=known, restart=rules.restart(words))
    elif c["action"] == "blocked": s = act(ws, sid, "siteyes", "block", why=c["why"], kind=flow.cause(words))
    else:       # he has been spoken to, so give him another day
        db.run("UPDATE stages SET quiet_since=?, alerted=NULL, due=? WHERE id=? AND status='manager'", db.stamp(), db.day(flow.DAYS["manager"]), sid)
        s = flow.stage(ws, sid)
    sent = None
    if c["action"] == "move_date": sent = mail.queue(s, "DELAYED", flow.last_delay(sid), "Call: " + c["summary"])
    elif c["action"] == "blocked": sent = mail.queue(s, "BLOCKED", {"kind": flow.last_delay(sid)["kind"]}, "Call: " + c["summary"])
    db.run("UPDATE calls SET undo=? WHERE id=?", json.dumps({"was": was, "now": picture(s), "delay": delay, "mail": sent}), call)
    p = None if quiet else talk.contact(s)
    if p:
        need = rules.missing(len(flow.photos(s)), flow.cert_ok(s)) if c["action"] == "will_send" and s["status"] == "manager" else ""
        talk.tell(p, f"{who} noted this from your call about {title(s)}:\n{c['summary']}" + (f"\nPlease send {need} here." if need else "") + "\nIf that is wrong, reply here.", s)
    return s, c["summary"]

def also(s):
    """The other stages where the same project manager has not replied. One call often settles them all."""
    p = talk.contact(s)
    return [x for x in db.rows("SELECT * FROM stages WHERE ws=? AND status='manager' AND alerted IS NOT NULL AND id<>? ORDER BY plan, id", s["ws"], s["id"]) if p and (talk.contact(x) or {}).get("id") == p["id"]]

def log_all(found, who, words, voice=False):
    """The same note for several stages. He gets one message about it. Returns the stages it was saved on."""
    done = []
    for s in found:
        try: done.append(log(s, who, words, voice, quiet=True))
        except Refused:
            if len(found) == 1 or not checks.has_words(words): raise
    if done and (p := talk.contact(done[0][0])):
        talk.tell(p, f"{who} noted this from your call about {len(done)} stages:\n{done[0][1]}\n\n{daily.names([s for s, _ in done])}\n\nIf that is wrong, reply here.")
    return done
