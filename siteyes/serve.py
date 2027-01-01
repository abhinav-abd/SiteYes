"""What the live server runs. One process only: two would both answer Telegram."""
from .__main__ import background, load_env
from .check_ai import live
from .web import create_app

load_env()
background()
live()
app = create_app()
