"""What people may type into a form. Each check returns the tidy value, or raises Refused with what to fix."""
import re, unicodedata
from datetime import date
from . import db
from .flow import Refused

# A mobile number the way people write it: 98200 11111, 098200 11111, +91 98200-11111. Another country needs its + code.
PHONE = r"((\+?91|0)[ \-]*)?[6-9]([ \-]*[0-9]){9}|\+(?!91)[1-9]([ \-]*[0-9]){7,14}"
PHONE_HELP = "Give a 10 digit mobile number, like 98200 11111. For another country, change +91 to its code."
EMAIL = r"[a-z0-9_%+'-]+(\.[a-z0-9_%+'-]+)*@([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,24}"

def tidy(text): return " ".join("".join(c for c in str(text or "") if unicodedata.category(c) not in ("Cc", "Cf") or c in "\t\n\u200c\u200d").split())
def letters(text): return sum(unicodedata.category(c)[0] == "L" for c in text)
def has_words(text): return any(unicodedata.category(c)[0] in "LN" for c in str(text or ""))
def odd(text, extra): return next((c for c in text if unicodedata.category(c)[0] not in "LMN" and c not in " \u200c\u200d" + extra), None)

def person(text):
    name = tidy(text)
    if letters(name) < 2: raise Refused("Type the name in letters.")
    if c := odd(name, ".,'’-()"): raise Refused(f"A name cannot have {c} in it.")
    return name[:60]

def project(text):
    name = tidy(text)
    if len(name) < 2 or not has_words(name): raise Refused("Give the project's name.")
    return name[:80]

def email(text):
    found = str(text or "").strip().lower()
    if not re.fullmatch(EMAIL, found) or len(found) > 200 or len(found.split("@")[0]) > 64: raise Refused("Check the email address. It should look like name@company.com.")
    return found

def phone(text):
    """Kept in one shape, so it can be tapped to call."""
    found = str(text or "").strip()
    if not re.fullmatch(PHONE, found, re.A): raise Refused(PHONE_HELP)
    digits = re.sub(r"\D", "", found)
    if found.startswith("+") and not digits.startswith("91"): return "+" + digits
    return f"+91 {digits[-10:-5]} {digits[-5:]}"

def phone_with(code, number):
    """The two boxes together: the country code, +91 unless changed, and the number."""
    code, number = re.sub(r"[\s+]", "", str(code or "")) or "91", str(number or "").strip()
    if not re.fullmatch(r"[1-9][0-9]{0,3}", code, re.A): raise Refused("Check the country code. It should look like +91.")
    return phone(number if code == "91" or number.startswith("+") else f"+{code}{number.lstrip('0')}")

def phone_ok(text):
    try: return bool(phone(text))
    except Refused: return False

def tower(text):
    name = re.sub(r"^tower\s+", "", tidy(text), flags=re.I)
    if not has_words(name): raise Refused("Give the tower a letter, number or name, like B.")
    if c := odd(name, ".-/&()_"): raise Refused(f"A tower's name cannot have {c} in it.")
    return name[:40]

def stage(text):
    name = tidy(text)
    if letters(name) < 2: raise Refused("Give the stage a name, like 7th floor slab.")
    if (m := re.search(r"\b(\d+)(?:st|nd|rd|th) floor", name, re.I)) and int(m[1]) > 120: raise Refused("Check the floor. It can be up to 120.")
    return name[:80]

def day(text, label="date"):
    """A real date, in a year that makes sense for a building."""
    try: found = date.fromisoformat(text or "")
    except (TypeError, ValueError): raise Refused(f"Give the {label} as a real date.")
    if not year_ok(found): raise Refused(f"Check the year of the {label}.")
    return found

def year_ok(d): return db.today().year - 5 <= d.year <= db.today().year + 15

def password(text, mail=""):
    if len(text) < 10: raise Refused("Use at least 10 characters for the password.")
    if len(text) > 200: raise Refused("That password is too long.")
    if len(set(text.lower())) < 4 or text.isspace() or text.lower() in ("1234567890", "password123", "0123456789", mail.lower(), mail.lower().split("@")[0]): raise Refused("Please choose a password that is harder to guess.")
    return text
