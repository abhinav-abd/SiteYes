"""Every box people type into: good values are tidied, bad ones are refused with what to fix."""
import re
from datetime import date
import pytest
from siteyes import checks, db, stages
from siteyes.flow import Refused
from test_door import Browser, app, asha, limits       # noqa: F401

@pytest.mark.parametrize("given,kept", [("9820011111", "+91 98200 11111"), ("98200 11111", "+91 98200 11111"), ("098200-11111", "+91 98200 11111"), ("+91 98200 11111", "+91 98200 11111"), ("919820011111", "+91 98200 11111"),
                                        ("+1 415 555 2671", "+14155552671"), ("+971 50 123 4567", "+971501234567"), ("9999999999", "+91 99999 99999")])
def test_good_phone_numbers(given, kept): assert checks.phone(given) == kept and checks.phone(kept) == kept

@pytest.mark.parametrize("given", ["9999999999999999.999", "99999999999", "982001111", "12345678", "0000000000", "1234567890", "+91 982001111", "+91 98200 111111", "+919820011111234", "abc9820011111", "98200 11111<b>", "98200 11111 98200", "९८२००१११११", "+0 98200 11111", ""])
def test_bad_phone_numbers(given):
    with pytest.raises(Refused): checks.phone(given)

def test_names_towers_and_stages():
    assert checks.person("  Ravi   Kumar ") == "Ravi Kumar" and checks.person("सुनील जोशी") == "सुनील जोशी" and checks.person("D'Souza-Rao Jr.") and checks.person("Site Manager 2")
    assert checks.project("99 Acres") and checks.tower("Tower UB-T1") == "UB-T1" and checks.tower("ए") and checks.stage("Plinth") and checks.stage("120th floor slab")
    for check, bad in ((checks.person, ("", "999", "@@@", "R", "Ravi<script>", "ravi@b.co")), (checks.project, ("", "...", "P")), (checks.tower, ("", "@@", "B<b>", "---")), (checks.stage, ("", "999", "!!!", "200th floor slab"))):
        for text in bad:
            with pytest.raises(Refused): check(text)

def test_emails():
    assert checks.email(" Asha.K+crm@Green-Acres.co.in ") == "asha.k+crm@green-acres.co.in"
    for bad in ("a@b", "a@b.c", "a@b.c1", "a@b..com", "a..b@c.com", ".a@b.com", "a b@c.com", "a@b.com,c@d.com", "a@-b.com", "aé@b.co", "x" * 65 + "@b.com", ""):
        with pytest.raises(Refused): checks.email(bad)

def test_passwords():
    assert checks.password("correct horse 9")
    for bad in ("short", " " * 12, "aaaaaaaaaaaa", "1234567890", "x" * 201, "asha@example.com"):
        with pytest.raises(Refused): checks.password(bad, "asha@example.com")

def test_dates(monkeypatch):
    monkeypatch.setattr(db, "today", lambda: date(2027, 1, 2))
    assert checks.day("2022-01-01") and checks.day("2042-12-31")
    for bad in ("1999-01-01", "0027-01-05", "2207-01-05", "2027-02-31", "soon", "", None):
        with pytest.raises(Refused): checks.day(bad)

def test_flat_numbers():
    for good in ("401-404", "401, 402 and 403", "A-101 to A-104", "Flats 401-402"): assert stages.wrong_flats(good) is None and len(stages.flats(good)) > 1, good
    for bad, why in (("401, @@, 403", "@@"), ("404-401", "smaller"), ("401", "at least two"), ("101-190", "60 flats"), ("all", "all")): assert why in stages.wrong_flats(bad), bad

def test_a_wrong_phone_number_is_explained_and_nothing_typed_is_lost(asha):
    r = asha.form("/people", what="add", name="Dev", role="sales", tower="UB-T1", phone="9999999999999999.999")
    assert r.status_code == 400 and "10 digit mobile number" in r.text and 'value="Dev"' in r.text and 'value="UB-T1"' in r.text and 'value="sales" selected' in r.text and 'value="9999999999999999.999"' in r.text
    assert not db.rows("SELECT 1 FROM people WHERE name='Dev'")

def test_the_same_person_is_not_added_twice(asha):
    for n in range(2): r = asha.form("/people", what="add", name="Dev", role="manager", phone="98200 11111" if n else "+919820011111")
    assert "already on this project" in r.text and len(db.rows("SELECT 1 FROM people WHERE name='Dev'")) == 1
    assert asha.form("/people", what="add", name="Dev", role="manager", tower="C", phone="98200 11111").status_code == 200

def test_an_old_wrong_number_can_be_corrected(asha):
    asha.form("/people", what="add", name="Dev", role="manager", phone="98200 11111"); db.run("UPDATE people SET phone='9999999999999999999' WHERE name='Dev'")
    page = asha.c.get("/people").text; assert "looks wrong" in page and "Check Dev’s phone number" in page
    pid = str(db.row("SELECT id FROM people WHERE name='Dev'")["id"])
    r = asha.form("/people", what="phone", id=pid, phone="123"); assert r.status_code == 400 and r.text.count("10 digit mobile number, like") >= 1 and 'value="123"' in r.text
    asha.form("/people", what="phone", id=pid, phone="98200 22222"); assert db.row("SELECT phone FROM people WHERE id=?", pid)["phone"] == "+91 98200 22222" and "looks wrong" not in asha.c.get("/people").text

def test_stage_form(asha):
    good = {"tower": "B", "name": "4th floor flooring", "plan": db.day(5)}
    for bad in ({"tower": "@@"}, {"name": "999"}, {"name": "200th floor slab"}, {"plan": "1999-01-01"}, {"plan": "9999-12-31"}, {"units": "401, @@"}, {"each": "nan", "share": 10, "flats": 2}, {"each": 1, "share": 10, "flats": 2.7}, {"each": 1, "share": 10, "flats": "inf"}):
        r = asha.api("stage", **{**good, **bad}); assert r.status_code == 409 and r.json["error"], bad
    assert asha.api("stage", **good).status_code == 200
    sid = db.row("SELECT id FROM stages")["id"]
    assert asha.api("call", stage=sid, text=" ... ").status_code == 409 and asha.api("feedback", text="!!").status_code == 409

def test_excel_rows_get_the_same_checks(asha):
    from siteyes import excel
    ws = db.row("SELECT id FROM workspaces")["id"]
    out = excel.load(ws, "p.csv", f"Tower,Stage,Planned date\n@@,5th floor slab,{db.day(9)}\nB,999,{db.day(9)}\nB,5th floor slab,1999-01-01\nB,6th floor slab,{db.day(9)}\n".encode())
    assert out["added"] == 1 and len(out["skipped"]) == 3

@pytest.mark.parametrize("code,number,kept", [("+91", "9820011111", "+91 98200 11111"), ("", "9820011111", "+91 98200 11111"), ("91", "+91 98200 11111", "+91 98200 11111"), ("+971", "501234567", "+971501234567"), ("+44", "07911 123456", "+447911123456"), ("+1", "4155552671", "+14155552671")])
def test_country_code_and_number(code, number, kept): assert checks.phone_with(code, number) == kept

@pytest.mark.parametrize("code,number", [("+91", "98200111110"), ("+91", "987654321......"), ("+91", "987654321000000"), ("+91", "982001111"), ("abc", "9820011111"), ("+0", "9820011111"), ("+12345", "9820011111"), ("+971", "50"), ("+971", "12345678901234567")])
def test_wrong_country_code_or_number(code, number):
    with pytest.raises(Refused): checks.phone_with(code, number)

def test_a_manager_from_another_country(asha):
    page = asha.c.get("/people").text; assert 'value="+91"' in page and "/static/phone.js?v=" in page
    r = asha.form("/people", what="add", name="Omar", role="manager", code="+971", phone="50"); assert r.status_code == 400 and 'value="+971"' in r.text and 'value="50"' in r.text
    asha.form("/people", what="add", name="Omar", role="manager", code="+971", phone="501234567"); assert db.row("SELECT phone FROM people WHERE name='Omar'")["phone"] == "+971501234567"
