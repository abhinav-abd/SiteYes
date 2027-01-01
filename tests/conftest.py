import pytest
from siteyes import db, flow

@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TINYASR_DIR", "/nowhere")       # tests use a fake speech service
    for k in ("BOT_TOKEN", "BOT_USERNAME", "ANTHROPIC_API_KEY", "GROQ_API_KEY", "GROQ_MODELS", "CHECK_AI", "POSTHOG_KEY", "SPEECH_KEY", "RESEND_KEY", "MAIL_FROM", "PUBLIC_URL", "RAILWAY_PUBLIC_DOMAIN"):
        monkeypatch.delenv(k, raising=False)
    db.init()

@pytest.fixture
def ws():
    w = flow.new_workspace("Green Acres")
    for name, role in (("Asha", "crm"), ("Dev", "manager"), ("Sunny", "sales")):
        flow.add_person(w, name, role)
    return w

@pytest.fixture
def sid(ws):
    return flow.add_stage(ws, "B", "7th floor slab", db.day(1), 1.9, 18)

def four(sid, cert=True):
    s = db.row("SELECT * FROM stages WHERE id=?", sid)
    for n in range(4):
        db.run("INSERT INTO photos(stage_id,round,file_id) VALUES(?,?,?)", sid, s["round"], f"f{n}")
    if cert: db.run("UPDATE stages SET cert_file='doc:c:c.pdf', cert_no='AC-042' WHERE id=?", sid)
