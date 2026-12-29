import pytest
from datetime import date
from siteyes import db, rules

@pytest.fixture(autouse=True)
def tuesday(monkeypatch): monkeypatch.setattr(db, "today", lambda: date(2026, 12, 29))

@pytest.mark.parametrize("text,kind,when", [
    ("ho gaya, kal cast hua", "finished", "2026-12-28"), ("done today", "finished", "2026-12-29"), ("finished on 27 Dec", "finished", "2026-12-27"),
    ("kal tak ho jayega", "later", "2026-12-30"), ("not finished, 2 Jan", "later", "2027-01-02"), ("3 din aur lagenge", "later", "2027-01-01"),
    ("udya hoil", "later", "2026-12-30"), ("काल झाले", "finished", "2026-12-28"), ("कल हो जाएगा", "later", "2026-12-30"), ("next week", "later", "2027-01-05"),
    ("nahi hua", "later", None), ("cement nahi aaya", "blocked", None), ("work stopped, no steel", "blocked", None), ("ok sir", None, None), ("", None, None),
    ("friday tak", "later", "2027-01-01"), ("complete", "finished", None), ("31/12/2026 tak hoga", "later", "2026-12-31")])
def test_read(text, kind, when):
    k, w = rules.read(text)
    assert (k, w and w.isoformat()) == (kind, when)
