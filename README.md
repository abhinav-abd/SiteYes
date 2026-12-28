# SiteYes

Gets a finished construction floor ready for a payment demand: the site engineer's photos, the architect's certificate and the VP's approval, handed to the CRM team. Engineers, architects and VPs use Telegram. The CRM team and Sales use the website.

## Run it on your computer
1. `pip install -r requirements.txt`
2. Copy `env.example` to `.env` and paste your bot token.
3. `python -m siteyes`, then open http://127.0.0.1:5000

Tests: `pip install pytest`, then `python -m pytest -q`.
Check the AI on 30 replies (needs `ANTHROPIC_API_KEY`): `python tests/check_agent.py`. It must get 27 right.

## Put it online (Railway)
Any host works if it runs a Dockerfile, stays on and has a disk.
1. On railway.com choose **New project**, **Deploy from GitHub repo**, and pick this repository.
2. In the service, add a **Volume** with mount path `/data`. Without it, every update deletes your data.
3. Under **Variables**, add `BOT_TOKEN` and `ADMIN_KEY` (at least 16 random characters). Add `ANTHROPIC_API_KEY` for the AI and `POSTHOG_KEY` for analytics.
4. Under **Settings, Networking**, choose **Generate domain**. Open the address: the website should load.
5. Stop any copy of the bot on your own computer. Only one copy may use a bot token.

Keep it to one instance. Never put a key in GitHub or in a chat.

## Backups
The database is copied every day and kept for 7 days on the same disk. Also download a full backup from `/admin` each week. To restore, stop the server, then `python -m siteyes.backup restore FILE.zip`.

Forgot a password? A CRM team member can make a new link on the People page. If the only CRM person is locked out, run `python -m siteyes.reset EMAIL` on the server; it prints a one-time link code.

## Where things are
| File | Does |
|---|---|
| `flow.py` | The steps, and who may do what |
| `agent.py` | Chooses the next action, and checks it |
| `rules.py` | Reads replies without AI |
| `talk.py` | What SiteYes says, reminders and alerts |
| `telegram.py` | Telegram in and out |
| `web.py`, `door.py` | Website, app, login and people |
| `backup.py` | Backups |
