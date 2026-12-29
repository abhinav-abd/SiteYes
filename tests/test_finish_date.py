"""A reply can hold several dates. Only the finish date moves the plan."""
import pytest
from siteyes import db, rules

def d(n): return db.nice(db.day(n))

@pytest.mark.parametrize("text, kind, n", [
    ("work will resume on {5} and finish by {7}", "later", 7), ("will finish by {7}, work resumes {5}", "later", 7), ("work will resume {5} finish by {7}", "later", 7),
    ("steel comes on {3}, slab by {8}", "later", 8), ("{5} ko shuru hoga aur {8} tak ho jayega", "later", 8), ("work resumes on {5}", "later", None),
    ("will start on {5}, 2 days work", "later", None), ("work started on {-6} and finished on {-1}", "finished", -1), ("started on {-6}", None, None),
    ("will finish by {7}", "later", 7), ("{7}", "later", 7), ("delayed, will be done by {6}", "later", 6), ("done yesterday", "finished", -1)])
def test_the_finish_date_is_the_one_used(text, kind, n):
    for k in (-6, -1, 3, 5, 6, 7, 8): text = text.replace("{%d}" % k, d(k))
    got, when = rules.read(text)
    assert (got, when and when.isoformat()) == (kind, n and db.day(n)), text

@pytest.mark.parametrize("text, start, end", [("Reason: labour short, Start: {5}, End: {7}", 5, 7), ("Reason: labour short\nStart Date: {5}\nEnd Date: {7}", 5, 7), ("Labour short, {5}, {7}", 5, 7),
    ("Heavy rain\n{5}\n{7}", 5, 7), ("labour short, {5} to {7}", 5, 7), ("work will resume on {5} and finish by {7}", 5, 7), ("steel comes on {3}, slab by {8}", None, 8), ("finish by {7}", None, 7)])
def test_start_and_finish_in_one_message(text, start, end):
    for k in (3, 5, 7, 8): text = text.replace("{%d}" % k, d(k))
    assert (rules.restart(text), rules.read(text)[1].isoformat()) == (start and db.day(start), db.day(end))

@pytest.mark.parametrize("text, only", [("5 Jan", True), ("by 5 Jan", True), ("3 days", True), ("kal se", True), ("5/1", True), ("power cut since monday", False), ("steel comes 3 Jan", False), ("ok", False)])
def test_only_a_date(text, only): assert rules.only_date(text) == only
