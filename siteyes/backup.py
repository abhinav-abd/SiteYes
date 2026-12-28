"""Backups.
python -m siteyes.backup                     makes a full backup (database and photos)
python -m siteyes.backup restore FILE.zip    puts one back into DATA_DIR, keeping the old folder beside it"""
import os, shutil, sqlite3, sys, tempfile, zipfile
from pathlib import Path
from . import db

KEEP = 7

def copy_db(to):
    a, b = sqlite3.connect(db.folder() / "siteyes.db"), sqlite3.connect(to)
    with b: a.backup(b)
    b.execute("PRAGMA journal_mode=DELETE")
    b.close(); a.close()

def daily():
    """A copy of the database each day, the last 7 kept. It is on the same disk, so also download a full one."""
    folder = db.folder() / "backups"
    folder.mkdir(exist_ok=True)
    path = folder / f"{db.today()}.db"
    if path.exists(): return
    copy_db(folder / "part")
    (folder / "part").rename(path)
    for old in sorted(folder.glob("20*.db"))[:-KEEP]: old.unlink()

def full():
    folder = Path(tempfile.gettempdir()) / "siteyes-backup"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(mode=0o700)
    copy_db(folder / "siteyes.db")
    out = folder / f"siteyes-{db.today()}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.write(folder / "siteyes.db", "siteyes.db")
        for p in (db.folder() / "photos").iterdir(): z.write(p, "photos/" + p.name)
    (folder / "siteyes.db").unlink()
    return out

def restore(file):
    data = db.folder().resolve()
    new = data.parent / (data.name + "-restoring")
    shutil.rmtree(new, ignore_errors=True)
    (new / "photos").mkdir(parents=True)
    with zipfile.ZipFile(file) as z:
        for name in z.namelist():
            if name != "siteyes.db" and not (name.startswith("photos/") and "/" not in name[7:] and ".." not in name): raise SystemExit(f"Unexpected file in the backup: {name}")
            (new / name).write_bytes(z.read(name))
    if sqlite3.connect(new / "siteyes.db").execute("PRAGMA integrity_check").fetchone()[0] != "ok": raise SystemExit("The backup's database is damaged. Nothing was changed.")
    old = data.parent / f"{data.name}-before-{db.now():%Y%m%d-%H%M%S}"
    old.mkdir()
    for p in data.iterdir():            # the folder itself may be a mounted disk, so move what is inside it
        if p.name != "secret": shutil.move(str(p), old / p.name)
    for p in new.iterdir(): shutil.move(str(p), data / p.name)
    new.rmdir()
    return old

if __name__ == "__main__":
    from .__main__ import load_env
    load_env()
    if sys.argv[1:2] == ["restore"] and len(sys.argv) == 3: print("Restored. The earlier files are in", restore(sys.argv[2]))
    elif len(sys.argv) == 1: print("Saved", shutil.copy(full(), "."))
    else: print(__doc__)
