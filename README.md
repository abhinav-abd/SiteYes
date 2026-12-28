# Site milestone follow-up, version 1

## Run it
1. Install Python 3.10 or newer.
2. Unzip, then open a terminal in this folder.
3. `pip install -r requirements.txt`
4. Copy `env.example` to a new file named `.env` and paste your BotFather token in it.
   Never share this file or upload it anywhere.
5. `python app.py`
6. Open http://127.0.0.1:5000

## First test
1. Engineers: add a name and tower. Send the one-time link to that person (or to yourself).
2. They open it and press Start.
3. Ask site: fill the milestone and press Ask site.
4. On Telegram, reply Done, Not yet or Blocked.
5. Back on the web page (refresh), press Review.

## Updating from step 1
Stop the app. Copy the new files into your old folder. Keep your `.env` and `data.db`.

## Test the delays
- Add a Project manager under People and open their link from a second Telegram account.
- Reminder: set `REMINDER_HOUR=0`, restart, ask with reply-by today. It arrives within a minute.
- Manager alert: ask with reply-by yesterday and do not reply. It arrives within a minute.
- Delete `data.db` before the real pilot so test requests do not count.

## Good to know
- It runs only while this window is open and the computer is awake.
- The web page opens only on this computer and has no login.
- Data is in `data.db`, photos in `photos/`.
- With an API key, the engineer's text reply and request details are sent to Anthropic. Photos are not.

## Not in version 1
CRM integration, demand letters, AI photo checking, WhatsApp, dashboards.
