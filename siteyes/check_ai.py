"""Runs 36 replies in English, Hindi and Marathi past the AI. Needs 32 right.
python -m siteyes.check_ai                 the AI set in .env
python -m siteyes.check_ai rules           the fixed rules
python -m siteyes.check_ai groq:MODEL      one Groq model, slowly enough for the free plan
On the live server, CHECK_AI=MODEL,MODEL does the last one for each model and writes the score in the log. It uses its own empty database."""
import json, os, subprocess, sys, tempfile, threading, time
from pathlib import Path
from . import agent, db, flow, llm

NEED, patient = 32, 0       # patient: seconds between replies

def replies(): return json.loads((Path(__file__).parent / "replies.json").read_text(encoding="utf-8"))

def score(use):
    wrong = []
    for r in replies():
        got = use(r["text"], r["photos"])
        want = db.day(r["days"]) if r["days"] is not None else None
        if got.get("action") != r["action"] or (want and got.get("date") != want): wrong.append((r["text"], r["photos"], r["action"], want, got))
    return wrong

def hard(use):
    """Replies the fixed rules were not written for. Some have more than one good answer. Returns (how many, the wrong ones)."""
    wrong, rows = [], json.loads((Path(__file__).parent / "hard_replies.json").read_text(encoding="utf-8"))
    for r in rows:
        got = use(r["text"], r["photos"]); days = lambda n: (6 - db.today().weekday()) % 7 or 7 if n == "sunday" else n
        if not any(got.get("action") == a and (n is None or got.get("date") == db.day(days(n))) for a, n in r["ok"]): wrong.append((r["text"], r["photos"], "one of " + str(r["ok"]), None, got))
    return len(rows), wrong

def ask(text, photos):
    ws = flow.new_workspace("Check"); flow.add_person(ws, "Dev", "manager")
    sid = flow.add_stage(ws, "B", "7th floor slab", db.day(1)); flow.act(ws, sid, "crm", "ask")
    for n in range(photos): db.run("INSERT INTO photos(stage_id,round,file_id) VALUES(?,1,?)", sid, str(n))
    if photos >= flow.PHOTOS_NEEDED: db.run("UPDATE stages SET cert_file='doc:c:c.pdf' WHERE id=?", sid)
    db.run("UPDATE stages SET note=? WHERE id=?", text, sid)
    for n in range(6):
        if patient: time.sleep(patient)
        choice = agent.decide(flow.people(ws, "manager")[0], flow.stage(ws, sid), text)
        if not patient or choice["by"] == "ai" or choice["fallback"] or agent.only_proof(text) or agent.clear(text): break
        time.sleep(30)      # the limit for this minute was reached, so the rules answered. Ask the model again
    else: choice["fallback"] = True
    return {**choice, "action": "failed"} if choice.get("fallback") else choice

def live():
    """Scores each model in CHECK_AI, in its own process, away from real projects."""
    for model in [m.strip() for m in os.environ.get("CHECK_AI", "").split(",") if m.strip()]:
        env = {k: v for k, v in os.environ.items() if k not in ("BOT_TOKEN", "POSTHOG_KEY", "ANTHROPIC_API_KEY", "RESEND_KEY", "CHECK_AI", "ADMIN_KEY")}
        threading.Thread(target=subprocess.run, args=([sys.executable, "-m", "siteyes.check_ai", "groq:" + model],), kwargs={"env": env, "cwd": Path(__file__).parent.parent, "timeout": 7200}, daemon=True).start()

if __name__ == "__main__":
    from .__main__ import load_env
    load_env(); os.environ["DATA_DIR"] = tempfile.mkdtemp(); os.environ["AI_PER_WORKSPACE"] = "50"; db.init()
    what, label = (sys.argv[1:] or [""])[0], "AI check"
    if what == "rules":
        for k in ("ANTHROPIC_API_KEY", "GROQ_API_KEY"): os.environ.pop(k, None)
    elif what.startswith("groq:"):
        os.environ.pop("ANTHROPIC_API_KEY", None); os.environ["GROQ_MODELS"] = what[5:]; patient = 20; llm.explain = True; label += " " + what[5:]
    if what != "rules" and not llm.ready(): sys.exit("Set ANTHROPIC_API_KEY, or GROQ_API_KEY and GROQ_MODELS, first.")
    show = lambda found: [print(f"{label} WRONG: {text!r}, {photos} photos: wanted {action} {want or ''}, got {got.get('action')} {got.get('date') or ''} {got.get('question') or ''}", flush=True) for text, photos, action, want, got in found]
    wrong = score(ask); show(wrong)
    print(f"{label}: {36 - len(wrong)} of 36 right. {'Pass' if 36 - len(wrong) >= NEED else 'Below 32, do not use it'}", flush=True)
    n, wrong = hard(ask); show(wrong)
    print(f"{label}: {n - len(wrong)} of {n} hard replies right", flush=True)
