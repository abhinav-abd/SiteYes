# SiteYes
Run: `python -m siteyes` (needs `.env`, see `env.example`). Test: `python -m pytest -q`.

- One PR does one thing, on its own branch.
- The bot token and API keys stay in `.env`. Never commit, print or paste them.
- Tests use a fake Telegram and a fake AI.
- The agent never certifies, approves or raises a demand. Code checks every action it picks.
- Abhinav merges. Claude never does.
