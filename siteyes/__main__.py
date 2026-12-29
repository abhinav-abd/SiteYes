"""python -m siteyes"""
import os, threading, time
from pathlib import Path

def load_env(path=".env"):
    if Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))

def background():
    """Telegram and the clock, each in its own thread. Returns the bot's name, or None without a token."""
    from . import db, mail, talk, telegram
    db.init()
    def post():
        while True:
            try: mail.flush()
            except Exception as e: print("Email failed:", type(e).__name__, flush=True)
            time.sleep(10)
    if mail.on(): threading.Thread(target=post, daemon=True).start()
    if not os.environ.get("BOT_TOKEN"):
        print("No BOT_TOKEN: Telegram is off.", flush=True)
        return None
    talk.send = telegram.send
    telegram.learn_name()
    def clock():
        while True:
            telegram.learn_name()       # Telegram may have been unreachable at the start
            try: talk.clock()
            except Exception as e: print("Clock failed:", type(e).__name__, flush=True)
            time.sleep(60)
    threading.Thread(target=telegram.poll, daemon=True).start()
    threading.Thread(target=clock, daemon=True).start()
    return os.environ.get("BOT_USERNAME")

if __name__ == "__main__":
    load_env()
    from .web import create_app
    print("Bot:", background(), flush=True)
    create_app().run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")), threaded=True)
