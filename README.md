# SiteYes

Gets a construction stage, from foundation to possession, ready for a payment demand: site photos, the architect's certificate and the finish date, handed to the CRM team. SiteYes asks one person, the project manager, on Telegram. The CRM team and Sales use the website.

No reply for 24 hours: the CRM team is told to call. After the call they type or say what they heard, and the agent writes a summary and updates the stage. Any call note can be undone until something else happens on the stage.

## Run it on your computer
1. `pip install -r requirements.txt`
2. Copy `env.example` to `.env` and paste your bot token.
3. `python -m siteyes`, then open http://127.0.0.1:5000

Tests: `pip install pytest`, then `python -m pytest -q`.
Check the AI on 36 replies: `python -m siteyes.check_ai`. It must get 32 right.

The AI is Claude (`ANTHROPIC_API_KEY`) or, free, open models on Groq (`GROQ_API_KEY` and `GROQ_MODELS`). Groq allows about 100 requests a day for each model. When they are used up, fixed rules read the replies.

## Put it online (Railway)
Any host works if it runs a Dockerfile, stays on and has a disk.
1. On railway.com choose **New project**, **Deploy from GitHub repo**, and pick this repository.
2. In the service, add a **Volume** with mount path `/data`. Without it, every update deletes your data.
3. Under **Variables**, add `BOT_TOKEN` and `ADMIN_KEY` (at least 16 random characters). Add `ANTHROPIC_API_KEY` for the AI, `POSTHOG_KEY` for analytics, and `RESEND_KEY` for stage updates by email.
4. Under **Settings, Networking**, choose **Generate domain**. Open the address: the website should load.
5. Stop any copy of the bot on your own computer. Only one copy may use a bot token.

Telegram bots cannot listen to or record calls, so someone always tells SiteYes what was said. 

## Voice notes
The Dockerfile builds [TinyASR](https://github.com/dkaraush/tinyasr), Telegram's speech-to-text (Apache 2.0; trained mainly on YODAS v3, CC BY 3.0; uses Silero VAD, MIT). It hears Hindi, Marathi and English on the server, so no key is needed and recordings are not sent to another company. On Telegram SiteYes first says "I heard: … Is this right?" and does nothing until the person taps Yes. Recordings are not kept.

On your own computer, where TinyASR is not built, set `SPEECH_KEY` or type. `TINYASR_DIR` says where the files are.

Keep it to one instance. Never put a key in GitHub or in a chat.

## Backups
The database is copied every day and kept for 7 days on the same disk. Also download a full backup from `/admin` each week. To restore, stop the server, then `python -m siteyes.backup restore FILE.zip`.

Forgot a password? A CRM team member can make a new link on the People page. If the only CRM person is locked out, run `python -m siteyes.reset EMAIL` on the server; it prints a one-time link code.

## Where things are
| File | Does |
|---|---|
| `flow.py` | The steps, and who may do what |
| `agent.py` | Chooses the next action, and checks it |
| `llm.py` | Talks to Claude or Groq |
| `rules.py` | Reads replies without AI |
| `talk.py` | What SiteYes says, reminders and alerts |
| `calls.py` | Call notes and voice notes, turned into a summary |
| `checks.py` | What people may type into each field |
| `hear.py` | Voice notes to text, in its own process |
| `mail.py` | Stage updates by email, in one fixed layout |
| `telegram.py` | Telegram in and out |
| `web.py`, `door.py` | Website, app, login and people |
| `backup.py` | Backups |
