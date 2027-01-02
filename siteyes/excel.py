"""Reads a builder's plan (.xlsx or .csv) into stages. Any column order; title rows above the headings are fine."""
import csv, io, json, re, zipfile
from datetime import date, datetime, timedelta
from openpyxl import load_workbook
from . import checks, db, flow, stages
from .flow import Refused

# price is what the flats cost in full. amount is the demand for that stage only
COLUMNS = {"share": r"^(?!.*(complet|progress|done|cumul)).*(%|percent|\bshare\b|\bclp$)", "price": r"^(?!.*(demand|due|date)).*(price|\bvalue\b|\bcost\b|agreement (amount|amt))", "tower": r"tower|block|wing|building", "stage": r"stage|milestone|activity|work|slab", "date": r"plan|date|target|finish|due", "units": r"(flat|unit)s? ?(no|num|list)", "amount": r"amount|amt|demand|₹|\brs\b", "flats": r"flat|unit"}
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
MOST = 200

def sheets(name, data):
    name = name.lower()
    if name.endswith(".csv"):
        for code in ("utf-8-sig", "utf-16", "cp1252"):
            try: return [list(csv.reader(io.StringIO(data.decode(code))))[:2000]]
            except (UnicodeError, csv.Error): pass
        raise Refused("This file could not be read. Save it again as .xlsx and retry.")
    if not name.endswith(".xlsx"): raise Refused("Save the file as .xlsx or .csv, then upload it again.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > 60_000_000: raise Refused("This file is too large. Keep only the plan sheet and try again.")
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        found = [[list(r) for r in s.iter_rows(max_row=2000, max_col=60, values_only=True)] for s in book.worksheets[:10]]
        book.close()
        return found
    except Refused: raise
    except Exception: raise Refused("This file could not be read. Save it again as .xlsx and retry.")

def text(v): return "" if v is None else str(int(v)) if isinstance(v, float) and v.is_integer() else str(v).strip()

def headings(rows):
    for n, row in enumerate(rows[:15]):
        words, at = [text(c).lower() for c in row], {}
        for key, pattern in COLUMNS.items():
            hit = next((i for i, w in enumerate(words) if w and i not in at.values() and re.search(pattern, w)), None)
            if hit is not None: at[key] = hit
        if {"tower", "stage", "date"} <= at.keys(): return n, at
    return None

def day(v):
    """Indian order: day, then month."""
    if isinstance(v, datetime): return v.date()
    if isinstance(v, date): return v
    if isinstance(v, (int, float)): return date(1899, 12, 30) + timedelta(days=int(v)) if 30000 < v < 80000 else None
    s = text(v)
    if m := re.match(r"(\d{4})-(\d\d?)-(\d\d?)", s): y, mo, d = map(int, m.groups())
    elif m := re.fullmatch(r"(\d\d?)[/.\-](\d\d?)[/.\-](\d{4}|\d\d)", s): d, mo, y = map(int, m.groups())
    elif (m := re.fullmatch(r"(\d\d?)(?:st|nd|rd|th)?[\s\-]*([a-z]{3})[a-z]*[\s,\-]*(\d{4}|\d\d)", s, re.I)) and m[2].lower() in MONTHS: d, mo, y = int(m[1]), MONTHS.index(m[2].lower()) + 1, int(m[3])
    else: return None
    try: return date(y + 2000 if y < 100 else y, mo, d)
    except ValueError: return None

def crore(v, heading):
    s, heading = re.sub(r"[₹,\s]|^rs\.?", "", text(v).lower()), heading.lower()
    m = re.match(r"\d+(\.\d+)?", s)
    if not m: return 0
    n, unit = float(m[0]), s[m.end():]
    if unit.startswith("cr"): out = n
    elif unit.startswith("l"): out = n / 100
    elif re.search(r"\bcr|crore", heading): out = n
    elif re.search(r"lakh|lac", heading): out = n / 100
    else: out = n / 1e7 if n > 1000 else n
    return round(out, 4) if out <= 10000 else 0

def percent(v):
    """10, "10%" or an Excel cell formatted as 10%, which holds 0.1."""
    m = re.match(r"\d+(\.\d+)?", text(v))
    if not m: return 0
    n = float(m[0])
    if isinstance(v, float) and 0 < n < 1: n = round(n * 100, 4)
    return n if n <= 100 else 0

def load(ws, name, data):
    for rows in sheets(name, data):
        if found := headings(rows): return add(ws, rows, *found)
    raise Refused("This file needs three columns with headings: Tower, Stage and Planned finish. Please add them and try again.")

def add(ws, rows, top, at):
    """Adds what it can and explains every row it could not add. A stage already in progress is never changed."""
    old = {(s["tower"].lower(), n.lower()): s for s in db.rows("SELECT * FROM stages WHERE ws=?", ws) for n in {s["name"], s["plan_name"] or s["name"]}}
    cell = lambda r, k: r[at[k]] if k in at and at[k] < len(r) else None
    new, moved, skipped, seen, room = [], [], [], set(), min(MOST, 500 - len(old))
    for n, r in enumerate(rows[top + 1:], top + 2):
        if not any(text(c) for c in r): continue
        tower = re.sub(r"^(tower|block|wing|building)\s*", "", text(cell(r, "tower")), flags=re.I)[:40]
        stage = text(cell(r, "stage"))[:80]
        if stage and not stages.on_site(stage):
            skipped.append(f"Row {n}, {stage}: {stages.NO_SITE_WORK}"); continue
        if not tower or not stage:
            skipped.append(f"Row {n}: no {'stage' if tower else 'tower'}"); continue
        try: tower, stage = checks.tower(tower), checks.stage(stage)
        except Refused as no: skipped.append(f"Row {n}: {no}"); continue
        label, key, plan = f"Row {n}, Tower {tower}, {stage}", (tower.lower(), stage.lower()), day(cell(r, "date"))
        if not plan: skipped.append(f"{label}: {'date not understood' if text(cell(r, 'date')) else 'no planned date'}")
        elif not checks.year_ok(plan): skipped.append(f"{label}: check the year")
        elif key in seen: skipped.append(f"{label}: listed twice")
        elif key in old and old[key]["status"] not in ("planned", "draft"): skipped.append(f"{label}: already in progress")
        elif key in old and old[key]["plan"] == plan.isoformat(): skipped.append(f"{label}: already here")
        elif key in old: moved.append((old[key], plan.isoformat()))
        elif len(new) >= room: skipped.append(f"Row {n} onwards: only {room} stages can be added at once"); break
        else:
            flats = re.match(r"\d+", text(cell(r, "flats")))
            units = stages.flats(cell(r, "units"))
            flats = flats or (re.match(r"\d+", text(cell(r, "units"))) if not units else None)
            flats, title = len(units) or (min(5000, int(flats[0])) if flats else 0), lambda k: text(cell(rows[top], k))
            amount, price, share = crore(cell(r, "amount"), title("amount")), crore(cell(r, "price"), title("price")), percent(cell(r, "share"))
            one = re.search(r"flat|unit|avg|average", title("price"), re.I)         # the price of one flat, not of all of them
            if price and not amount and (why := "no share (%)" if not share else "no number of flats" if one and not flats else ""): skipped.append(f"{label}: added, but with no amount, because it has {why}")
            if not price and not amount:      # something was written there, but it is not a number we can use
                if bad := [title(k) for k in ("amount", "price") if text(cell(r, k)) and text(cell(r, k)) not in ("0", "-")]: skipped.append(f"{label}: added, but with no amount. Check {bad[0]}")
            price = price * (flats if one else 1)
            new.append((tower, stage, plan.isoformat(), amount, flats, 0 if amount else price, 0 if amount else share, units))
        seen.add(key)
    ids = [flow.add_stage(ws, t, s, p, a, f, price=full, share=share, units=units) for t, s, p, a, f, full, share, units in new]
    back = [{**{k: s[k] for k in ("id", "plan", "ask_on", "status")}, "to": plan} for s, plan in moved]
    for s, plan in moved: flow.act(ws, s["id"], "crm", "plan", plan=plan)
    db.run("UPDATE workspaces SET undo=? WHERE id=?", json.dumps({"added": ids, "moved": back, "at": db.stamp()}) if ids or back else None, ws)
    return {"added": len(ids), "moved": len(back), "skipped": skipped}

UNTOUCHED = """status IN ('planned','draft') AND round=1 AND id NOT IN (SELECT stage_id FROM delays WHERE ws=stages.ws) AND id NOT IN (SELECT stage_id FROM calls WHERE ws=stages.ws)
  AND id NOT IN (SELECT stage_id FROM messages WHERE ws=stages.ws AND stage_id IS NOT NULL)"""

def last(ws):
    """What can still be undone from the last upload, or None."""
    saved = json.loads(db.row("SELECT undo FROM workspaces WHERE id=?", ws)["undo"] or "null")
    if not saved: return None
    ready = {x["id"] for x in db.rows(f"SELECT id FROM stages WHERE ws=? AND {UNTOUCHED}", ws)}
    added, plans = len(ready & set(saved["added"])), {x["id"]: x["plan"] for x in db.rows("SELECT id, plan FROM stages WHERE ws=? AND status IN ('planned','draft')", ws)}
    moved = sum(plans.get(s["id"]) == s.get("to", plans.get(s["id"], "")) for s in saved["moved"])
    return {"added": added, "moved": moved, "at": saved.get("at")} if added or moved else None

def undo(ws):
    """Takes back the last upload, except stages that anyone has worked on since."""
    kept, saved = 0, db.row("SELECT undo FROM workspaces WHERE id=?", ws)["undo"]
    if not saved: raise Refused("There is nothing to undo.")
    saved = json.loads(saved)
    for sid in saved["added"]:
        db.run(f"DELETE FROM stages WHERE id=? AND ws=? AND {UNTOUCHED}", sid, ws)
        kept += bool(db.row("SELECT 1 FROM stages WHERE id=? AND ws=?", sid, ws))
    for s in saved["moved"]:
        db.run("UPDATE stages SET plan=?, ask_on=?, status=? WHERE id=? AND ws=? AND status IN ('planned','draft') AND plan=COALESCE(?,plan)", s["plan"], s["ask_on"], s["status"], s["id"], ws, s.get("to"))
    db.run("UPDATE workspaces SET undo=NULL WHERE id=?", ws)
    return kept

def sample():
    """A small plan with two mistakes in it, to show what happens."""
    f = lambda n: (db.today() + timedelta(days=n)).strftime("%d %b %Y")
    return "\n".join(["Project plan,,,", "Tower,Stage,Planned finish,Flat numbers", f"C,Booking,{f(1)},", f"C,2nd floor slab,{f(27)},", f"C,2nd floor brickwork,{f(45)},201-204", f"D,14th floor slab,{f(1)},", "A,10th floor slab,,", f"B,7th floor slab,{f(3)},"]).encode()
