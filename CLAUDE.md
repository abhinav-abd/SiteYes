# SiteYes
Run: `python -m siteyes` (needs `.env`, see `env.example`). Test: `python -m pytest -q`.

- One PR does one thing, on its own branch.
- The bot token and API keys stay in `.env`. Never commit, print or paste them.
- Tests use a fake Telegram, a fake AI and a fake speech service.
- The agent never raises a demand, and a stage is ready only with 4 photos and the architect's certificate. A call can never make it ready. Code checks every action it picks.
- Abhinav merges. Claude never does.
