import pytest
from siteyes import db, flow

@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    for k in ("BOT_TOKEN", "ANTHROPIC_API_KEY", "POSTHOG_KEY"):
        monkeypatch.delenv(k, raising=False)
    db.init()

@pytest.fixture
def ws():
    w = flow.new_workspace("Green Acres")
    for name, role in (("Asha", "crm"), ("Ravi", "engineer"), ("Meera", "architect"), ("Mr Shah", "vp"), ("Dev", "manager"), ("Sunny", "sales")):
        flow.add_person(w, name, role)
    return w

@pytest.fixture
def sid(ws):
    return flow.add_stage(ws, "B", "7th floor slab", db.day(1), 1.9, 18)

def four(sid):
    s = db.row("SELECT * FROM stages WHERE id=?", sid)
    for n in range(4):
        db.run("INSERT INTO photos(stage_id,round,file_id) VALUES(?,?,?)", sid, s["round"], f"f{n}")
