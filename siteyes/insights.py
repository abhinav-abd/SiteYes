"""What SiteYes and the project managers have told each other, counted for the CRM team. It only reads what is already stored."""
from collections import Counter
from datetime import datetime
from statistics import median
from . import db, flow, talk

def minutes(a, b): return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 60
def usual(some): return round(median(some)) if some else None

def questions(ws, since):
    """Each time a stage was asked about, and how long the first reply took in minutes. None means no reply yet."""
    lost = {(h["stage_id"], h["at"]) for h in db.rows("SELECT stage_id, at FROM history WHERE ws=? AND action='not delivered'", ws)}
    asked, heard, out = {}, {}, []      # "delivered" is a question that reached him later, when he joined
    for h in db.rows("SELECT stage_id, at, action FROM history WHERE ws=? AND action IN ('ask','send_back','delivered') ORDER BY id", ws):
        if h["action"] == "delivered" or (h["stage_id"], h["at"]) not in lost: asked.setdefault(h["stage_id"], []).append(h["at"])
    for m in db.rows("SELECT stage_id, at FROM messages WHERE ws=? AND mine=1 AND stage_id IS NOT NULL ORDER BY id", ws): heard.setdefault(m["stage_id"], []).append(m["at"])
    for sid, times in asked.items():
        for at, after in zip(times, times[1:] + ["9999"]):
            if at < since: continue
            first = next((x for x in heard.get(sid, ()) if at <= x < after), None)
            out.append((sid, minutes(at, first) if first else None))
    return out

def report(ws, days=30):
    """days=0 means everything so far."""
    since = db.day(-days) if days else ""
    stages = {s["id"]: s for s in db.rows("SELECT * FROM stages WHERE ws=?", ws)}
    managers = flow.people(ws, "manager")
    mine = {sid: (talk.contact(s) or {}).get("id") for sid, s in stages.items()}
    told = db.rows("SELECT m.who, m.person_id, m.stage_id, m.mine, m.text, m.photos, m.at FROM messages m LEFT JOIN people p ON p.id=m.person_id JOIN workspaces w ON w.id=m.ws WHERE m.ws=? AND (p.role='manager' OR p.id IS NULL) AND (m.mine=1 OR m.tg_id IS NOT NULL OR w.sample=1) AND m.at>=? ORDER BY m.id", ws, since)
    calls = db.rows("SELECT stage_id FROM calls WHERE ws=? AND at>=?", ws, since)
    delays = db.rows("SELECT * FROM delays WHERE ws=? AND at>=?", ws, since)
    asked = questions(ws, since)

    def part(who=None):
        ours = lambda sid: who is None or mine.get(sid) == who
        got = [m for m in told if m["mine"] and (who is None or m["person_id"] == who)]
        q = [t for sid, t in asked if ours(sid)]
        return {"asked": len(q), "answered": sum(t is not None for t in q), "usual": usual([t for t in q if t is not None]), "in": len(got), "out": sum(not m["mine"] and (who is None or m["person_id"] == who) for m in told),
                "photos": sum(m["photos"] for m in got), "calls": sum(ours(c["stage_id"]) for c in calls), "last": got[-1]["at"] if got else None}

    moved = [d for d in delays if d["new"]]
    late = [(datetime.fromisoformat(d["new"][:10]) - datetime.fromisoformat(d["old"][:10])).days for d in moved]
    names = {p["id"]: p["name"] for p in managers}
    return {"days": days, **part(), "managers": len(managers), "contacted": len({m["person_id"] for m in told if not m["mine"]}), "replied": len({m["person_id"] for m in told if m["mine"]}),
            "dates": len(moved), "certs": sum(bool(s["cert_file"]) and (s["finished"] or "9999") >= since for s in stages.values()),
            "proved": db.row("SELECT COUNT(DISTINCT stage_id) n FROM history WHERE ws=? AND action='finish' AND at>=?", ws, since)["n"],
            "raise": usual([(datetime.fromisoformat(s["raised_at"][:10]) - datetime.fromisoformat(s["finished"][:10])).days for s in stages.values() if s["raised_at"] and s["finished"] and s["raised_at"] >= since]),
            "delays": len(delays), "late": usual([n for n in late if n > 0]), "why": [{"kind": k, "n": n} for k, n in sorted(Counter(k for d in delays if d["kind"] for k in d["kind"].split(",")).items(), key=lambda x: (-x[1], x[0]))],
            "people": [{"name": p["name"], "tower": p["tower"], **part(p["id"])} for p in managers],
            "latest": [{"id": m["stage_id"], "who": names.get(m["person_id"]) or m["who"] or "Project manager", "m": talk.title(stages[m["stage_id"]]), "text": m["text"], "photos": m["photos"], "at": m["at"]} for m in told[::-1] if m["mine"] and m["stage_id"] in stages][:10]}
