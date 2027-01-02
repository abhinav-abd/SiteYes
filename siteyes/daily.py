"""One message a day when several stages need an answer, then one question at a time.
His place in the list is kept in people.run: {"ids": stages still to ask, the current one first, "all": how many there were}."""
import json
from . import db, events, flow, form, talk
from .flow import title

OPEN = (*form.STEPS[:4], "why", "units")      # he is still answering something about the stage

def run(p): return json.loads((db.row("SELECT run FROM people WHERE id=?", p["id"]) or {}).get("run") or "{}")
def keep(p, left): db.run("UPDATE people SET run=? WHERE id=?", json.dumps(left) if left and left["ids"] else None, p["id"])
def more(p): return len(run(p).get("ids", ())) > 1

def waiting(p):
    """The stages only he can answer about now, soonest first."""
    return [s for s in db.rows("SELECT * FROM stages WHERE ws=? AND status='manager' ORDER BY plan, id", p["ws"]) if (c := talk.contact(s)) and c["id"] == p["id"]]

def names(found, most=6):
    return "\n".join(title(s) for s in found[:most]) + (f"\nand {len(found) - most} more" if len(found) > most else "")

def ask(p, found, intro=""):
    """One stage: the question itself. Several: one message with a Start button."""
    if len(found) == 1 or not p or not p["chat_id"]: return [s for s in found if talk.announce(s, intro)]
    n = len(found)
    left = "\n".join(title(s) + (" (finished, proof missing)" if s["done_on"] else "") for s in found[:6]) + (f"\nand {n - 6} more" if n > 6 else "")
    hello = f"Reminder: {n} stages still need an answer" if intro else f"Hi {p['name']}. {n} stages need an answer"
    if not talk.tell(p, f"{hello}:\n{left}\n\nTap Start and I will ask about one at a time.", None, [("Start", f"go:{p['id']}")]): return [s for s in found if talk.announce(s, intro)]
    for s in found: talk.reached(s, p)
    return found

def begin(p):
    found = waiting(p)
    if not found:
        keep(p, None)
        return talk.tell(p, "Nothing is waiting for you now. Thank you.")
    events.track(p["ws"], "daily_started", stages=len(found))
    keep(p, {"ids": [s["id"] for s in found], "all": len(found)})
    question(p)

def question(p):
    left = run(p); s = db.row("SELECT * FROM stages WHERE id=?", left["ids"][0]); n = left["all"]
    talk.step(p, None, s["id"])       # what he types next is about this stage
    talk.announce(s, f"{n - len(left['ids']) + 1} of {n}" if n > 1 else "", later=n > 1)

def later(p, sid):
    """He cannot say now. That is an answer too: he is asked again tomorrow, and nobody has to call before the day after."""
    db.run("UPDATE stages SET quiet_since=?, alerted=NULL WHERE id=? AND status='manager'", db.stamp()[:10] + " 23:59", sid)
    left = run(p)
    if left and left["ids"][0] == sid: return go_on(p, skip=True)
    talk.tell(p, "Noted. I will ask you again tomorrow.", flow.stage(p["ws"], sid))

def go_on(p, skip=False):
    """After each of his messages: is this stage done for now? Then ask about the next one."""
    left = run(p)
    if not left: return
    p = db.row("SELECT * FROM people WHERE id=?", p["id"])
    now = db.row("SELECT * FROM stages WHERE id=?", left["ids"][0])
    if now and not skip and (now["status"] == "manager" or p["step"] in OPEN and p["stage_id"] == now["id"]): return
    ready = {s["id"] for s in waiting(p)}
    left["ids"] = [x for x in left["ids"][1:] if x in ready]
    keep(p, left)
    if left["ids"]: return question(p)
    still = len(ready)
    if p["step"] != "cert": talk.step(p, None)
    talk.tell(p, "That is all for now. Thank you." + (f" {still} stage{'s' if still > 1 else ''} still need{'' if still > 1 else 's'} an answer, so I will ask again tomorrow." if still else ""))

def nobody(p, found):
    """One day without a reply. One alert for each project manager, however many stages."""
    name, phone = (p["name"], p["phone"]) if p else ("the project manager", None)
    call = f"Please call{' ' + phone if phone else ''}. After the call, reply to this message with a voice note or a short text."
    said = talk.silent(p, name, found[0])
    if len(found) == 1: return talk.alert(found[0], f"{f'{title(found[0])}: {said}' if found[0]['done_on'] else f'{said} about {title(found[0])}'}.{talk.money(found[0])}\n{call} I will log it and update the stage.")
    talk.alert(found[0], f"{talk.silent(p, name)} about {len(found)} stages:\n{names(found)}\n\n{call} You can log one call for all of them.", about=None)
