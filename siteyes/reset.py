"""python -m siteyes.reset EMAIL: a new one-time link for someone who is locked out."""
import secrets, sys
from . import db
from .__main__ import load_env

if __name__ == "__main__":
    load_env()
    if len(sys.argv) != 2: sys.exit(__doc__)
    code = secrets.token_urlsafe(12)
    changed, _ = db.run("UPDATE people SET code=?, pw=NULL WHERE email=?", code, sys.argv[1].lower())
    print(f"Open /join/{code} on the website" if changed else "No account has that email.")
