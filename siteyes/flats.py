"""Finishing work goes flat by flat. The project manager says which flats are done, and the rest become their own stage."""
import re
from . import db, flow, rules, talk

def of(s): return [u for u in (s["units"] or "").split(",") if u]
def open_(s): return len(of(s)) > 1 and s["picked"] != "="          # "=" means he has told us
def picked(s): return [u for u in (s["picked"] or "").split(",") if u in of(s)]
def named(s, text): return [u for u in of(s) if len(u) > 2 and re.search(rf"\b{re.escape(u)}\b", text or "", re.I)]
def buttons(s): return [("✓ " + u if u in picked(s) else u, "u-" + u) for u in of(s)[:40]] + [("All", "u-all"), ("Done", "u-done")]

def ask(p, s, lead=""):
    s = flow.stage(s["ws"], s["id"])
    talk.step(p, "units", s["id"])
    talk.tell(p, (lead + "\n" if lead else "") + "Which flats are finished? Tap each one, then Done. You can also type them, like: " + ", ".join(of(s)[:2]), s, talk.press(s, buttons(s)))

def tap(p, s, what):
    if s["status"] != "manager" or not open_(s): return talk.tell(p, "This stage has already moved on.", s)
    if what == "done":
        if not picked(s): return talk.tell(p, "Tap the finished flats first.", s)
        talk.said(p, s, "Flats " + ", ".join(picked(s)))
        return settle(p, s, picked(s))
    if what == "all":
        talk.said(p, s, "All flats")
        return settle(p, s, of(s))
    now = picked(s)
    db.run("UPDATE stages SET picked=? WHERE id=?", ",".join(u for u in of(s) if (u in now) != (u == what)), s["id"])

def settle(p, s, done):
    """These flats are finished. The others are asked about again in a week, or when he gives a date."""
    rest = flow.split(s, done)
    talk.step(p, None, s["id"])
    if rest: talk.tell(p, f"Noted. I will ask you about flats {', '.join(of(rest))} on {db.nice(rest['plan'])}.", rest)
    db.run("UPDATE stages SET picked='=' WHERE id=?", s["id"])
    return talk.settle(p, s["id"], "done" if not s["done_on"] else "")

def typed(p, text):
    """He typed the flats instead of tapping them."""
    if p["step"] != "units" or not text: return False
    s = db.row("SELECT * FROM stages WHERE id=?", p["stage_id"])
    if not s or s["status"] != "manager" or not open_(s): return False
    t = rules.clean(text)
    got = of(s) if re.fullmatch(r"(all|sab|sagle|everything)( flats| done)?", t) else [u for u in of(s) if re.search(rf"\b{re.escape(u.lower())}\b", t)]
    if not got or re.search(rules.NOT, t): return False
    talk.said(p, s, text)
    settle(p, s, got)
    return True
