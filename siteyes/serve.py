"""What the live server runs. One process only: two would both answer Telegram."""
from .__main__ import background, load_env
from .web import create_app

load_env()
background()
app = create_app()
