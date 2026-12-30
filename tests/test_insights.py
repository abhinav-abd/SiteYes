"""The insights page counts what is stored, and never guesses."""
from siteyes import calls, db, flow, insights, talk
from test_telegram import PDF, ask, tg

def back(minutes, sid):
    """Make everything so far older."""
    for table in ("messages", "history"): db.run(f"UPDATE {table} SET at=strftime('%Y-%m-%d %H:%M', at, '-{minutes} minutes') WHERE stage_id=?", sid)

def test_nothing_yet(ws, sid):
    r = insights.report(ws); assert (r["asked"], r["in"], r["usual"], r["late"], r["latest"]) == (0, 0, None, None, [])

def test_a_full_answer_is_counted(tg, ws, sid):
    ask(ws, sid); back(90, sid); tg.msg(1, "3 days more, labour short"); r = insights.report(ws)
    assert (r["asked"], r["answered"], r["usual"], r["contacted"], r["replied"], r["managers"]) == (1, 1, 90, 1, 1, 1)
    assert (r["delays"], r["dates"], r["why"]) == (1, 1, [{"kind": "labour", "n": 1}]) and r["latest"][0]["text"] == "3 days more, labour short" and r["people"][0]["answered"] == 1
    back(60, sid); ask(ws, sid); tg.msg(1, "done today"); tg.msg(1, photos=4); tg.msg(1, **PDF); r = insights.report(ws)
    assert (r["asked"], r["answered"], r["photos"], r["certs"], r["proved"]) == (2, 2, 4, 1, 1) and r["out"] > 2

def test_silence_and_calls(tg, ws, sid):
    ask(ws, sid); calls.log(flow.stage(ws, sid), "Asha", "all fine"); r = insights.report(ws); assert (r["asked"], r["answered"], r["calls"], r["people"][0]["calls"]) == (1, 0, 1, 1)

def test_a_late_reply_belongs_to_the_latest_question(tg, ws, sid):
    ask(ws, sid); back(600, sid); db.run("INSERT INTO history(ws,stage_id,at,who,action) VALUES(?,?,?,'CRM team','ask')", ws, sid, db.stamp()); tg.msg(1, "done today")
    assert [t for _, t in insights.questions(ws, "")] == [None, 0]

def test_old_things_only_count_in_all_time(tg, ws, sid):
    ask(ws, sid); tg.msg(1, "3 days more, labour short"); back(60 * 24 * 40, sid); db.run("UPDATE delays SET at='2020-01-01 09:00'")
    assert (insights.report(ws)["in"], insights.report(ws)["delays"], insights.report(ws, 0)["in"], insights.report(ws, 0)["delays"]) == (0, 0, 1, 1)

def test_a_question_that_was_not_delivered_does_not_count(ws, sid):
    db.run("UPDATE people SET chat_id=NULL"); ask(ws, sid); assert insights.report(ws)["asked"] == 0

def test_two_managers_and_other_projects_stay_apart(tg, ws, sid):
    other = flow.new_workspace("Other"); flow.add_person(other, "Zed", "manager"); s2 = flow.add_stage(other, "Z", "Plinth", db.day(1)); flow.act(other, s2, "crm", "ask")
    db.run("INSERT INTO messages(ws,person_id,stage_id,mine,text,at) SELECT ?,id,?,1,'secret',? FROM people WHERE name='Zed'", other, s2, db.stamp())
    flow.add_person(ws, "Ravi", "manager"); ask(ws, sid); r = insights.report(ws)
    assert len(r["people"]) == 2 and "secret" not in str(r) and sum(p["asked"] for p in r["people"]) == 1
