"""Runs the 30 test replies. Needs 27 right.
python tests/check_agent.py          asks the real model (ANTHROPIC_API_KEY and MODEL from .env, costs a few cents)
python tests/check_agent.py rules    checks the fixed rules"""
import json, sys, tempfile, os
from pathlib import Path
sys.path[:0] = [str(Path(__file__).parent.parent), str(Path(__file__).parent)]
from siteyes import agent, db, flow, rules

def score(use):
    wrong = []
    for r in json.loads((Path(__file__).parent / "replies.json").read_text(encoding="utf-8")):
        got = use(r["text"], r["photos"])
        want = db.day(r["days"]) if r["days"] is not None else None
        if got.get("action") != r["action"] or (want and got.get("date") != want): wrong.append((r["text"], r["photos"], r["action"], want, got))
    return wrong

def ask_model(text, photos):
    ws = flow.new_workspace("Check"); flow.add_person(ws, "Ravi", "engineer")
    sid = flow.add_stage(ws, "B", "7th floor slab", db.day(1)); flow.act(ws, sid, "crm", "ask")
    for n in range(photos): db.run("INSERT INTO photos(stage_id,round,file_id) VALUES(?,1,?)", sid, str(n))
    db.run("UPDATE stages SET note=? WHERE id=?", text, sid)
    choice = agent.decide(flow.people(ws, "engineer")[0], flow.stage(ws, sid), text)
    return {**choice, "action": "failed"} if choice.get("fallback") else choice

if __name__ == "__main__":
    from siteyes.__main__ import load_env
    load_env(); os.environ["DATA_DIR"] = tempfile.mkdtemp(); db.init()
    if "rules" not in sys.argv and not os.environ.get("ANTHROPIC_API_KEY"): sys.exit("Put ANTHROPIC_API_KEY in .env first.")
    wrong = score((lambda t, n: rules.decide(n, t)) if "rules" in sys.argv else ask_model)
    for w in wrong: print("WRONG", *w, sep=" | ")
    print(f"{30 - len(wrong)} of 30 right. {'Pass' if len(wrong) <= 3 else 'Below 27: try MODEL=claude-sonnet-5-6'}")
