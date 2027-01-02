import re, zipfile
import pytest
from siteyes import backup, db, door, flow, web
from siteyes.web import create_app

@pytest.fixture(autouse=True)
def limits(): web.hits.clear()

@pytest.fixture
def app(): return create_app()

class Browser:
    def __init__(self, app): self.c = app.test_client()
    def form(self, path, follow=True, action=None, **data):
        csrf = re.search(r'name="csrf" value="(\w+)"', self.c.get(path).text)[1]
        return self.c.post(action or path, data={"csrf": csrf, **data}, follow_redirects=follow)
    def signup(self, email="asha@example.com", project="Green Acres"):
        return self.form("/signup", name="Asha", project=project, email=email, password="correct horse 9")
    def api(self, path, **body): return self.c.post("/api/" + path, json=body, headers={"X-SiteYes": "1"})

@pytest.fixture
def asha(app):
    b = Browser(app); r = b.signup(); assert "People<small>Green Acres</small>" in r.text
    return b

def test_every_page_needs_a_login_except_the_public_ones(app):
    app_rules = {r.rule for r in app.url_map.iter_rules()}
    public = {"/", "/app", "/sample", "/signup", "/login", "/logout", "/join/<code>", "/privacy", "/admin", "/healthz", "/static/<path:filename>", "/api/sample"}
    c = app.test_client()
    for rule in app_rules - public:
        path = re.sub(r"<[^>]+>", "1", rule)
        get, post = c.get(path), c.post(path, json={}, headers={"X-SiteYes": "1"})
        assert get.status_code in (302, 401, 405) and post.status_code in (302, 401, 403, 405), rule
        if get.status_code == 302: assert get.location == "/login"

def test_signup_login_logout(app, asha):
    asha.form("/account", action="/logout")
    assert asha.c.get("/people").status_code == 302
    assert "do not match" in asha.form("/login", email="asha@example.com", password="wrong password").text
    asha.form("/login", email="ASHA@example.com", password="correct horse 9")
    assert asha.c.get("/api/state").json["me"]["workspace"] == "Green Acres"
    assert "already has an account" in Browser(app).signup().text
    assert "correct horse" not in str(db.rows("SELECT * FROM people"))

def test_bad_signups(app):
    for bad in ({"password": "short"}, {"email": "nope"}, {"project": ""}):
        r = Browser(app).form("/signup", **{"name": "A", "project": "P", "email": "a@b.co", "password": "long enough 1", **bad})
        assert r.status_code == 400 and 'role="alert"' in r.text

def test_guessing_is_slowed(app, asha):
    b = Browser(app)
    for _ in range(9): r = b.form("/login", email="asha@example.com", password="guess guess 1")
    assert "Too many tries" in r.text

def test_forms_from_other_sites_are_refused(app, asha):
    for path in ("/people", "/signup", "/login", "/logout", "/account"): assert asha.c.post(path, data={"what": "remove", "id": "1"}).status_code == 403

def test_no_telegram_link_until_the_bots_name_is_known(app, asha, monkeypatch):
    from siteyes import telegram
    asha.form("/people", what="add", name="Ravi", role="manager", phone="98200 11111")
    page = asha.c.get("/people").text; assert "not ready yet" in page and "t.me/" not in page and "t.me/" not in asha.c.get("/account").text
    monkeypatch.setenv("BOT_USERNAME", ""); answers = [None, {"username": "real_bot"}]
    monkeypatch.setattr(telegram, "api", lambda m: answers.pop(0))
    for _ in range(3): telegram.learn_name()
    assert not answers and "https://t.me/real_bot?start=" in asha.c.get("/people").text

def test_invites_and_roles(app, asha, monkeypatch):
    monkeypatch.setenv("BOT_USERNAME", "real_bot")
    asha.form("/people", what="add", name="Sunny", role="sales")
    asha.form("/people", what="add", name="Ravi", role="manager", tower="Tower B", phone="98200-11111")
    page = asha.c.get("/people").text
    assert "https://t.me/" in page and "Tower B, <span class="num">+91 98200 11111<" in page
    assert "?start=" in asha.c.get("/account").text, "the CRM team can turn on Telegram alerts"
    link = re.search(r"/join/[\w-]+", page)[0]
    s = Browser(app); assert "Join Green Acres" in s.c.get(link).text
    s.form(link, email="sunny@example.com", password="sales sales 12")
    assert s.c.get(link).status_code == 404, "a link works once"
    assert s.c.get("/api/state").json["me"]["role"] == "sales"
    assert s.c.get("/people").status_code == 403
    sid = asha.api("stage", tower="B", name="7th floor slab", plan=db.day(1)).json["items"][0]["id"]
    for path, body in (("act", {"stage": sid, "action": "ask", "as": "crm"}), ("stage", {"tower": "C", "name": "x", "plan": db.day(1), "as": "crm"}), ("tap", {"stage": sid, "what": "when", "as": "manager"}), ("reply", {"stage": sid, "text": "x", "as": "manager"})):
        assert s.api(path, **body).status_code == 409
    who = db.row("SELECT id FROM people WHERE name='Sunny'")["id"]
    asha.form("/people", what="link", id=who); assert s.c.get("/api/state").status_code == 401, "a new link logs the old one out"

def test_setup_list_shrinks_as_things_are_done(app, asha, monkeypatch):
    monkeypatch.setenv("BOT_USERNAME", "real_bot")
    todo = lambda: [t for t, _ in asha.c.get("/api/state").json["me"]["todo"]]
    assert "Add your project manager" in todo()[0] and "alerts" in todo()[1]
    assert "phone number" in asha.form("/people", what="add", name="Dev", role="manager").text
    asha.form("/people", what="add", name="Dev", role="manager", phone="98200 11111")
    assert "Send Dev the Telegram link" in todo()[0] and "wa.me" in asha.c.get("/people").text
    db.run("UPDATE people SET chat_id=id"); assert todo() == [] and "Setup is done" in asha.c.get("/people").text

def test_projects_cannot_see_each_other(app, asha):
    sid = asha.api("stage", tower="B", name="7th floor slab", plan=db.day(1)).json["items"][0]["id"]
    (db.folder() / "photos" / "p.jpg").write_bytes(b"site")
    pid = db.run("INSERT INTO photos(stage_id,round,file_id,name) VALUES(?,1,'f','p.jpg')", sid)[1]
    db.run("UPDATE stages SET cert_file='doc:f:p.jpg' WHERE id=?", sid)
    assert asha.c.get(f"/photo/{pid}").data == asha.c.get(f"/cert/{sid}").data == b"site"
    eve = Browser(app); eve.signup("eve@example.com", "Rival")
    assert eve.c.get(f"/photo/{pid}").status_code == 404 and eve.c.get(f"/cert/{sid}").status_code == 409
    assert eve.api("act", stage=sid, action="ask").status_code == 409 and eve.c.get("/api/state").json["items"] == []
    boss = db.row("SELECT id FROM people WHERE name='Asha' AND ws=1")["id"]
    eve.form("/people", what="remove", id=boss); assert db.row("SELECT 1 FROM people WHERE id=?", boss)

def test_names_cannot_inject_html(app, asha):
    asha.form("/people", what="add", name="<script>x</script>", role="manager", phone="9820011111")
    assert "<script>x" not in asha.c.get("/people").text

def test_password_change_and_delete(app, asha):
    other = Browser(app); other.form("/login", email="asha@example.com", password="correct horse 9")
    asha.form("/account", what="password", password="correct horse 9", new="another horse 9")
    assert other.c.get("/api/state").status_code == 401 and asha.c.get("/api/state").status_code == 200
    assert "not your current" in asha.form("/account", what="delete", password="wrong").text
    assert "deleted" in asha.form("/account", what="delete", password="another horse 9").text and not db.rows("SELECT 1 FROM people")

def test_admin(app, monkeypatch):
    b = Browser(app); assert b.c.get("/admin").status_code == 404
    monkeypatch.setenv("ADMIN_KEY", "k" * 20)
    assert "not right" in b.form("/admin", key="guess", what="numbers").text
    assert "Reached ready for demand" in b.form("/admin", key="k" * 20, what="numbers").text
    assert b.form("/admin", key="k" * 20, what="backup").data[:2] == b"PK"

def test_backup_can_be_restored(ws, sid):
    (db.folder() / "photos" / "a.jpg").write_bytes(b"photo")
    saved = backup.full()
    flow.delete_workspace(ws); (db.folder() / "photos" / "a.jpg").unlink()
    old = backup.restore(saved)
    assert flow.stage(ws, sid)["name"] == "7th floor slab" and (db.folder() / "photos" / "a.jpg").read_bytes() == b"photo"
    assert (old / "siteyes.db").exists()
    with zipfile.ZipFile(saved) as z: assert "secret" not in z.namelist()

def test_daily_copies_are_kept_for_a_week(ws):
    folder = db.folder() / "backups"; folder.mkdir()
    for n in range(10): (folder / f"2020-01-{n + 10}.db").write_text("x")
    backup.daily(); backup.daily()
    assert len(list(folder.glob("*.db"))) == 7 and (folder / f"{db.today()}.db").exists()

def test_a_visitor_sees_the_home_page_before_anything_else(app, asha):
    c = app.test_client(); home = c.get("/").text
    assert c.get("/app").location == "/" and c.get("/app?stage=5").location == "/login"
    assert 'href="/signup">Start your project' in home and 'href="/sample">Try a sample' in home and 'href="/login">Log in' in home
    assert c.get("/sample").status_code == 200 and c.post("/api/sample", json={}, headers={"X-SiteYes": "1"}).status_code == 200
    assert c.get("/app").location == "/" and c.get("/api/state").json["me"]["sample"], "the sample stays at its own address"
    mine = asha.c.get("/"); assert "Open your project" in mine.text and "/signup" not in mine.text and "Log in" not in mine.text and mine.headers["Cache-Control"] == "no-store"
    assert asha.c.get("/app").status_code == 200 and asha.c.get("/sample").location == "/app"
    db.run("UPDATE people SET pw='changed' WHERE email='asha@example.com'"); assert asha.c.get("/app").location == "/login" and "Log in" in asha.c.get("/").text

def test_account_shows_one_line_per_setting_and_opens_the_one_in_use(asha):
    page = asha.c.get("/account").text; assert page.count('class="sec"') >= 3 and 'name="sec" open' not in page and "Wait for it before a demand" in page
    page = asha.form("/account", what="password", password="wrong", new="another horse 9").text
    part = page[page.index('name="sec" open'):]; assert part.index("Change password") < part.index("not your current password") < part.index("Delete this project")

def test_people_folds_the_form_once_there_is_a_manager(asha):
    assert 'name="sec" open' in asha.c.get("/people").text
    asha.form("/people", what="add", name="Dev", role="manager", phone="98200 11111"); assert 'name="sec" open' not in asha.c.get("/people").text
    assert 'name="sec" open' in asha.form("/people", what="add", name="9", role="manager", phone="98200 11111").text, "a mistake keeps the form open"

def test_one_call_note_can_cover_every_stage_he_is_silent_about(asha):
    asha.form("/people", what="add", name="Dev", role="manager", code="+91", phone="9820011111"); ws = db.row("SELECT ws FROM people WHERE name='Dev'")["ws"]
    ids = [flow.add_stage(ws, "B", f"Level {n}", db.day(1), locked=True) for n in (1, 2, 3)]
    for i in ids: flow.act(ws, i, "siteyes", "ask")
    db.run("UPDATE stages SET alerted='x' WHERE id IN (?,?)", *ids[:2]); new = db.day(9)
    out = asha.api("call", stage=ids[0], text=f"Labour short, will finish on {db.nice(new)}", all=True).get_json()
    assert [x["plan"] for x in out["items"]] == [new, new, db.day(1)], "only the ones that need a call"
