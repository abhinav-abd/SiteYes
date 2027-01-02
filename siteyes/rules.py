"""Fixed rules that read a short reply from site in English, Hindi or Marathi (Latin or Devanagari letters).
They never guess: when a reply is unclear they ask."""
import re
from datetime import date, timedelta
from . import db, stages
from .flow import CAUSES, PHOTOS_NEEDED

MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6, "somvar": 0, "somwar": 0, "mangalvar": 1, "mangalwar": 1,
        "budhvar": 2, "budhwar": 2, "guruvar": 3, "guruwar": 3, "shukravar": 4, "shukrawar": 4, "shanivar": 5, "shaniwar": 5, "ravivar": 6, "raviwar": 6}
WEEKDAY = {"mon": "(day)?", "tue": "(s|sday)?", "wed": "(nesday)?", "thu": "(r|rs|rsday)?", "fri": "(day)?", "sat": "(urday)?", "sun": "(day)?"}      # so "month" is not Monday
NUM = {"ek": 1, "one": 1, "do": 2, "don": 2, "two": 2, "teen": 3, "tin": 3, "three": 3, "char": 4, "chaar": 4, "four": 4, "paanch": 5, "panch": 5, "five": 5,
       "six": 6, "chhe": 6, "saat": 7, "saath": 7, "seven": 7, "dus": 10, "das": 10, "ten": 10}
DEVA = {"हो गया": " ho gaya ", "झाले": " zale ", "झालं": " zale ", "पूरा": " pura ", "नहीं": " nahi ", "नाही": " nahi ", "कल": " kal ", "उद्या": " udya ",
        "काल": " kaal ", "आज": " aaj ", "परसों": " parso ", "परवा": " parwa ", "होगा": " hoga ", "होईल": " hoil ", "जाएगा": " jayega ", "जायेगा": " jayega ",
        "दिन": " din ", "महीने": " month ", "महीना": " month ", "महिने": " month ", "महिना": " month ", "महिन्य": " month ", "दिवस": " divas ", "बंद": " band ", "सीमेंट": " cement ", "स्टील": " steel ", "ड्रॉइंग": " drawing ", "मटेरियल": " material ", "लेबर": " labour ", "देरी": " delay ", "डिले": " delay ", "हफ्ते": " hafte ", "हफ्ता": " hafta ", "एक ": " ek ", "रुका": " ruka ", "बाकी": " baki ",
        "हो गई": " ho gaya ", "हो गए": " ho gaya ", "झाली": " zale ", "झाला": " zale ", "पूर्ण": " pura ", "खत्म": " khatam ", "ख़त्म": " khatam ", "तैयार": " ready ", "तयार": " ready ",
        "शुरू": " shuru ", "शुरु": " shuru ", "सुरू": " shuru ", "चालू": " chalu ", "तक": " tak ", "पर्यंत": " tak ", "होगी": " hoga ", "जाएगी": " jayega ", "जायेगी": " jayega ", "लगेगा": " lagega ", "लगेंगे": " lagenge ",
        "लेट": " late ", "उशीर": " ushir ", "मजदूर": " labour ", "मज़दूर": " labour ", "कामगार": " labour ", "ड्राइंग": " drawing ", "और": " aur ", "आणि": " ani ", "फिर": " phir ", "आठवड": " week ", "हफ़्ते": " hafte ", "सप्ताह": " week ", "अगले": " agle "}
# the same month or weekday, however it is spelt. Longest first, so that no name is cut in half
DEVA_DATE = {"जनवरी": "jan", "जानेवारी": "jan", "फरवरी": "feb", "फ़रवरी": "feb", "फेब्रुवारी": "feb", "मार्च": "mar", "अप्रैल": "apr", "एप्रिल": "apr", "मई": "may", "जून": "jun", "जुलाई": "jul", "जुलै": "jul", "अगस्त": "aug", "ऑगस्ट": "aug",
             "सितंबर": "sep", "सितम्बर": "sep", "सप्टेंबर": "sep", "अक्टूबर": "oct", "अक्तूबर": "oct", "ऑक्टोबर": "oct", "नवंबर": "nov", "नवम्बर": "nov", "नोव्हेंबर": "nov", "दिसंबर": "dec", "दिसम्बर": "dec", "डिसेंबर": "dec",
             "सोमवार": "somvar", "मंगलवार": "mangalvar", "मंगळवार": "mangalvar", "बुधवार": "budhvar", "गुरुवार": "guruvar", "गुरूवार": "guruvar", "शुक्रवार": "shukravar", "शनिवार": "shanivar", "रविवार": "ravivar", "इतवार": "ravivar",
             "तारीख": "tarikh", "तारखे": "tarikh", "दो": "do", "दोन": "don", "तीन": "teen", "चार": "char", "पांच": "panch", "पाँच": "panch", "पाच": "panch", "दस": "das", "दहा": "das"}

WRONG = r"\b(galat|galti|galat ?fehmi|chuk|chukun|chukicha|wrong|mistake|incorrect|not true|nahi bola|nahi kaha|nahi bolla|did ?n.?t say|never said|ruko|cancel)\b"      # he takes something back
SENDING = r"\b(bhej\w*|send\w*|share\w*|upload\w*|pathav\w*|dunga|deta)\b"      # about the photos, not about the work
PART = r"(?<!\d)\d{1,2}(\.\d+)? ?(%|percent|per cent|pratishat|takke)|\b(almost|nearly|partly|partially|half|aadha|aadhi|adha|ardha|ardhe|thoda baki|jab|when)\b"       # "80% complete" is not finished
NOT = r"\b(not|nhi|nahi|nahin|nai|nahiye|n't|isn'?t|baki|baaki|pending|incomplete|adhura|half|remaining|abhi tak)\b"
BLOCK = r"\b(block(ed)?|stuck|stopped|(material|steel|cement|sand|paise|paisa) (khatam|khalas|over|finished|sampla)|kharab|kharaab|breakdown|broke down|ruka|ruk gaya|band|shortage|(approve|approval) nahi|(ka |ke )?wait kar|no (steel|cement|labour|labor|material|power|water)|waiting for|material nahi|steel nahi|cement nahi|labour nahi|labor nahi|kamgar nahi|strike|(drawings?|material|labou?r|steel|cement|approval) (abhi |ka |ki |ke )?(problem|issue|late|pending|not|nahi|nahin|delay(ed)?|baki)|(problem|issue) (hai|with|of))\b"
LENGTH = r"\b(\d+|ek|do|don|teen|tin|char|one|two|three|four) ?(day|din|divas|week|haft|month|mahin)"
LATE = r"\b(delay(ed)?|late|postponed?|extend(ed)?|shift(ed)?|deri|ushir)\b"
DONE = r"\b(done|finished|finsh?ed|finishd|finised|complt?e?d|complited|compleated|compelted|completed?|complete|ho ?gaya|hogaya|ho ?gya|ho ?gaye|ho ?gae|ho ?gayi|ho ?gai|ho chuka|zal[ea]|jhal[ea]|zhal[ea]|pura|poora|cast hua|cast (yesterday|today|on)|casted|over|khatam|ready)\b"
FUTURE = r"\b(will|hoga|hogi|ho ?jaye?ga|hojayega|jayega|jaega|hoil|hou jail|karenge|tak|by|expected|lagega|lagenge|more|next|udya|tomorrow|tonight|\w+(?:ega|egi|enge|unga|aychay|aycha)|in \d+|(new|revised|naya|nayi|nai|navin) (date|tarikh|tareekh)|(date|tarikh) (is|shifted|moved|change[ds]?))\b"

_MON = "|".join(MONTHS)
ORDINAL = {w: i + 1 for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split())}
ORDINAL |= {"thirtieth": 30, "thirty first": 31} | {f"twenty {w}": 20 + n for w, n in list(ORDINAL.items())[:9]}
LETTER = r"[\u0900-\u0963\u0970-\u097f]"       # a Devanagari letter or sign, without its digits or full stop

def clean(text):
    text = re.sub(r"\s*\n\s*", ", ", (text or "").strip()).lower().replace("’", "'")
    text = re.sub(r"[०-९]", lambda m: str(int(m[0])), text).replace("।", ".")
    for k, v in sorted(DEVA_DATE.items(), key=lambda x: -len(x[0])):
        text = re.sub(rf"(?<!{LETTER}){k}(?!{LETTER})" if v in NUM else k, f" {v} ", text)
    for k, v in DEVA.items():       # whole short words only: "प्लेट" (plate) is not "लेट" (late)
        text = re.sub(rf"(?<!{LETTER}){k}" + (rf"(?!{LETTER})" if len(k) < 5 and v != " din " else ""), v, text)
    text = re.sub(r"\b(\d{1,2})(st|nd|rd|th) (?:of )?(?=" + _MON + r")|\b(\d{1,2}) of (?=" + _MON + ")", lambda m: (m[1] or m[3]) + " ", text)       # "10th of January"
    text = re.sub(r"\b(" + "|".join(sorted(ORDINAL, key=len, reverse=True)).replace(" ", "[ -]") + r") (?:of )?(?=" + _MON + ")", lambda m: f"{ORDINAL[m[1].replace('-', ' ')]} ", text)       # "tenth of January", but "fifth floor" stays
    return re.sub(r"\s+", " ", text).strip()

START = r"\b(resum\w*|restart\w*|start(s|ed|ing)?|begin\w*|began|shuru|suru|chalu)\b"
ENDS = r"\b(end(s|ing)?|finish\w*|complet\w*|done|ready|slab|cast\w*|ho ?ja\w*|ho ?gaya|pura|poora|khatam|zal[ea])\b"

GOING = r"\b(already|still) (working|going|started)|\bwork (is )?(going|on)\b|\b(kaam|kam) (chalu|chal)"
_NTH = r"\b(\d{1,2})(?:st|nd|rd|th)? ?(?:tarikh|tareekh|taarikh|tarik)\w*"
# a day with no month: "15 tak", "by the 15th". Not "floor 7 tak", and "7 tak ho gaya" can mean floors, so finished work needs "ko"
_BARE = r"(?<!floor )(?<!no )(?<!level )\b(\d{1,2}) ?(?:tak|ko|paryant)\b|\b(?:by|on|till|until) (?:the )?(\d{1,2})(?:st|nd|rd|th)?(?=$|[,.!]| (?:it|we|ho|hoga|for|and|but|definitely|sure|pakka)\b)"
_BARE_KO = r"(?<!floor )(?<!no )(?<!level )\b(\d{1,2}) ?ko\b"
_DAY = r"\b(\d{1,2} ?(?:tarikh|tareekh|taarikh|tarik)\w*|\d{1,2}(st|nd|rd|th)?[ \-]*(" + "|".join(MONTHS) + r")[a-z]*([ ,]+\d{4})?|(" + "|".join(MONTHS) + r")[a-z]* \d{1,2}|\d{4}-\d\d-\d\d|\d{1,2}[/.]\d{1,2}([/.]\d{2,4})?)\b"

def only_date(text):
    """Nothing but a date or a length of time, like "5 Jan tak" or "3 days"."""
    t = clean(text)
    left = re.sub(_DAY + r"|\b(\d+|" + "|".join(NUM) + "|" + "|".join(DAYS) + r"|[a-z]*day|days|din|divas|weeks?|haft[ea]|tomorrow|today|aaj|kal|udya|parso|parwa|next|by|on|in|from|after|more|aur|around|about|approx|date|tak|ko|se|me|mein|will|be|it|hoga|lagenge|start\w*|end|finish\w*|for)\b", "", t)
    return bool(find_date(t, True)) and not re.search(r"[^\W\d_]", left)

def iso(d): return d and d.isoformat()

def restart(text):
    """The day he says work starts again, as YYYY-MM-DD, or None. "5 Jan to 7 Jan" starts on the 5th."""
    t = clean(text)
    if re.search(r"\b(started|began|resumed|restarted)\b", t): return None
    starts = [x for x in parts(t) if re.search(START, x) and not re.search(ENDS, x) and find_date(x, True)]
    return iso(find_date(starts[0], True)) if starts else iso(min(two)) if (two := pair(t)) else None

def parts(t): return [x for x in re.split(r"[;,/]\s|\.\s|\s[-–]\s|\b(?:and|then|but|aur|phir|ani|to|till|until)\b|(?=\b(?:finish|complet|end(?: date)?\b))", t) if x and x.strip()]

def pair(t):
    """Two bare dates with nothing to say which is which: the start and the finish."""
    bare = [find_date(x, True) for x in parts(t) if re.search(_DAY, x) and not re.search(r"[^\W\d_]", re.sub(_DAY, "", x))]
    return bare if len(bare) == 2 and all(bare) else None

def about_finish(t):
    """Only the parts of a reply that can hold the finish date. "Resume on 5 Jan and finish by 7 Jan" is about 7 Jan."""
    bits = parts(t)
    dated = [x for x in bits if find_date(x, True)]
    starts = [x for x in dated if re.search(START, x) and not re.search(ENDS, x)]
    ends = [x for x in dated if x not in starts and re.search(ENDS, x)]
    if len(dated) > 1 and ends: return ends[-1]
    if not starts and (two := pair(t)): return max(two).isoformat() + " tak"
    if not starts: return t
    # "start on 5 Jan, 2 days work" does not say when it ends, so leave the length out and ask
    return ", ".join(x for x in bits if x not in starts and (re.search(LATE, x) or not re.search(LENGTH, x)))

def find_date(text, future):
    """future decides what 'kal' (yesterday or tomorrow) and a bare weekday mean."""
    now, sign = db.today(), 1 if future else -1
    if m := re.search(r"\b(\d{4})-(\d\d)-(\d\d)\b", text):
        return _make(*map(int, m.groups()))
    if m := re.search(r"\b(\d{1,2})(?:st|nd|rd|th|ko)?[ \-]*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(?:[ ,\-]+(20\d\d))?\b", text) or \
            re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]* (\d{1,2})(?:[ ,]+(20\d\d))?\b", text):
        a, b, year = m.groups()
        d, mon = (int(a), MONTHS[b]) if a.isdigit() else (int(b), MONTHS[a])
        return _make(int(year), mon, d) if year else _near(d, mon, future)
    if m := re.search(r"\b(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?\b", text):
        d, mon, y = m.groups()
        return _make(int(y) + (2000 if int(y) < 100 else 0), int(mon), int(d)) if y else _near(int(d), int(mon), future)
    if m := re.search(_NTH, text):
        return _month_day(int(m[1]), future)
    if m := re.search(_BARE if future else _BARE_KO, text):
        return _month_day(int(m[1] or m[2]) if future else int(m[1]), future)
    if "day before yesterday" in text: return now - timedelta(days=2)
    if re.search(r"\b(day after tomorrow|parso|parson|parwa)\b", text): return now + timedelta(days=2 * sign)
    if re.search(r"\b(tomorrow|udya)\b", text): return now + timedelta(days=1)
    if re.search(r"\b(yesterday|kaal)\b", text): return now - timedelta(days=1)
    if re.search(r"\bkal\b", text): return now + timedelta(days=sign)
    if m := re.search(r"\b(\d{1,2}|" + "|".join(NUM) + r")\s*(?:more |aur |or )?(day|din|divas|week|hafte|hafta|athvada)", text):
        n = int(m[1]) if m[1].isdigit() else NUM[m[1]]
        return now + timedelta(days=sign * n * (1 if m[2] in ("day", "din", "divas") else 7))
    if m := re.search(r"\b(\d{1,2}|" + "|".join(NUM) + r")\s*(?:more |aur |or )?(?:month|mahin)", text):
        return _months(now, sign * (int(m[1]) if m[1].isdigit() else NUM[m[1]]))
    if re.search(r"\b(today|aaj|aj)\b", text) or not future and re.search(r"\b(abhi|just now)\b", text): return now
    if re.search(r"\b(month ?end|end of (the |this )?month|(month|mahin\w*) (ke |ka |chya )?(end|akhir|aakhir|shevat)\w*)\b", text): return (now.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    if future and re.search(r"\b(sham|shaam|raat|tonight|evening|sandhyakali)\b", text): return now
    if re.search(r"\b(next week|agle hafte|pudhchya athvadyat)\b", text): return now + timedelta(days=7)
    for word, n in DAYS.items():
        if re.search(rf"\b{word}{WEEKDAY.get(word, '[a-z]*')}\b", text):
            gap = (n - now.weekday()) % 7 if future else (now.weekday() - n) % 7
            return now + timedelta(days=sign * (gap or 7 * future))
    return None

def _make(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return None

def _months(day, n):
    """The same day some months later. 31 Jan and one month is the last day of February."""
    at = day.year * 12 + day.month - 1 + n
    return next(x for d in range(day.day, 27, -1) if (x := _make(at // 12, at % 12 + 1, d))) if day.day > 28 else _make(at // 12, at % 12 + 1, day.day)

def _month_day(d, future):
    """"20 tarikh": the next 20th, or the last one for finished work."""
    first = db.today().replace(day=1)
    for n in range(0, 4):
        month = (first.year * 12 + first.month - 1) + (n if future else -n)
        found = _make(month // 12, month % 12 + 1, d)
        if found and (found >= db.today() if future else found <= db.today()): return found
    return None

def _near(d, m, future):
    now = db.today()
    found = _make(now.year, m, d)
    if found and future and found < now: found = _make(now.year + 1, m, d)
    if found and not future and found > now: found = _make(now.year - 1, m, d)
    return found

def read(text, hint=None):
    """Returns (kind, date): kind is finished, later, blocked or None."""
    t = clean(text)
    if not t: return None, None
    end = about_finish(t)
    if hint != "why" and re.fullmatch(r"(yes|yeah|yep|ya|haa?n?|ho|hoy|ji|ji haa?n|haa?n ji|ho na|✅)[ .!]*", t): return "finished", None      # to "Is it finished?"
    if hint != "why" and re.fullmatch(r"(no|nope|na|naa)[ .!]*", t): return "later", None
    if hint == "why": return "blocked", None
    if re.search(SENDING, t) and not re.search(DONE, t) and not re.search(LATE, t) and not re.search(r"\b(hoga|ho ?jaye?ga|finish|complete|work|kaam|slab)\b", t): return None, None
    if "?" in t and re.fullmatch(r"(is it )?(done|finished|complete|ho gaya)( kya)? ?\?+", t): return None, None      # he is asking, not telling
    # "shuttering ho gaya, slab kal": one thing is done and another is not
    bits = [x for x in re.split(r"[,;.]|\b(?:aur|and|but|par|lekin|pan)\b", t) if x.strip()]
    if len(bits) > 1 and any(re.search(DONE, x) for x in bits) and any(re.search(r"\b(kal|parso|udya|tomorrow)\b", x) and not re.search(DONE + r"|\b(hua|hui|tha|thi)\b|" + SENDING, x) for x in bits): return "unsure", None
    # a delay with a date is a new date, even when a reason comes with it. "Late, but cast yesterday" is finished
    late, done_late = re.search(LATE, t), False
    if late and re.search(DONE, t) and not re.search(NOT, t) and not re.search(PART, t) and not re.search(FUTURE, t) and not re.search(LENGTH, t):
        if not re.search(r"\b(cast(ed)?|done|finished|completed|pura|poora|zal[ea])\b", t): return None, None
        done_late = True
    elif late and (when := find_date(end, True)): return "later", when
    if re.search(BLOCK, t):
        when = find_date(end, True) if re.search(FUTURE, t) else None
        return ("later", when) if when else ("blocked", None)
    if late and not done_late: return "later", None
    # "steel kal aayega": the day is when the steel comes, not when the work ends
    if re.search(r"\b(aaye?ga|aayegi|aane wala|aa raha|milega|milegi|com(e|es|ing)|arriv\w*|reach\w*|deliver\w*|yeil|yenar|yetil)\b", t) and re.search("|".join(CAUSES.values()), t) and not re.search(ENDS, t): return "later", None
    unfinished = re.search(NOT, t) or re.search(PART, t)
    if hint == "when" or unfinished or (re.search(FUTURE, t) and not re.search(r"\b(ho ?gaya|hogaya|cast hua|done|finished|completed|zal[ea])\b", t)):
        when = find_date(end, True)
        return ("later", when) if when or unfinished or hint == "when" or re.search(FUTURE, t) else (None, None)
    if re.search(DONE, t):
        when, ahead = find_date(end, False), find_date(end, True)
        # "slab done by 5 Jan", typed on 2 Jan, is a promise. Nobody means 5 Jan last year
        if when and when > db.today(): return "later", when
        if when and ahead and 0 < (ahead - db.today()).days < 180 and not re.search(r"\b20\d\d\b", t) and ((db.today() - when).days > 180 or re.search(r"\bby\b", t)): return "later", ahead
        return "finished", when
    if re.search(LENGTH, t) and not re.search(r"\b(ago|pehle|pahle|back|before)\b", t): return "later", find_date(end, True)       # a bare "1 week" is how long it still needs
    if when := find_date(end, False):
        # "kal" is yesterday or tomorrow, and "Monday" the last one or the next. After "When did the work finish?" it is the past
        if hint != "fin" and not re.search(_DAY, end):
            if re.search(r"\b(hai|hain|hona|hone|karna|ahe|aahe|planned|scheduled)\b", t) and not re.search(r"\b(hua|hui|gaya|gayi|tha|thi)\b", t): return "later", find_date(end, True)
            if re.search(r"\b(kal|parso|parson|parwa)\b", t) and not re.search(r"\b(hua|hui|gaya|gayi|tha|thi)\b", t): return "unsure", None
            if not re.search(r"\b(yesterday|kaal|today|aaj|aj|hua|hui|gaya|gayi)\b", t): return "later", find_date(end, True)
        if when < db.today() - timedelta(days=180): when = find_date(end, True)       # "7 Jan" typed in December is next month
        return "finished" if when <= db.today() else "later", when
    if end != t and not re.search(r"\b(started|began|resumed|restarted)\b", t): return "later", None       # only when work resumes
    return None, None

def number(text):
    """A certificate number like AC-042, if there is one."""
    m = re.search(r"\b(?!(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-/])[a-z]{1,8}[-/]\d[\w/-]*", text or "", re.I)
    return m[0][:60] if m else None

def missing(photos, cert):
    left = PHOTOS_NEEDED - photos
    need = ([f"{left} more photo{'s' if left > 1 else ''}" if photos else f"{PHOTOS_NEEDED} photos"] if left > 0 else []) + ([] if cert else ["the architect's certificate"])
    return " and ".join(need)

WHEN = (("Today", "d0"), ("Yesterday", "d1"))

def next_question(photos, cert, done, name="slab"):
    """One thing at a time: the date, the photos, then the certificate. Returns (question, buttons)."""
    if not done: return "When did the work finish? Tap one, or type the date.", WHEN
    if photos == 0: return f"Please send {PHOTOS_NEEDED} photos: {stages.photos(name)}.", ()
    if photos < PHOTOS_NEEDED: return f"I have {photos} of {PHOTOS_NEEDED} photos. Please send {PHOTOS_NEEDED - photos} more.", ()
    return "Got the photos. Last thing: send the architect's certificate, as a PDF or a photo.", ()

def decide(photos, cert, text, hint=None, done=None, name="slab"):
    """One action, in the same shape the agent uses. done is the finish date he already gave."""
    kind, when = read(text, hint)
    if kind == "unsure": return {"action": "ask", "question": "Is it finished? “Kal” can mean yesterday or tomorrow.", "buttons": (("Finished yesterday", "d1"), ("Not yet", "when")), "reason": "Kal can be yesterday or tomorrow."} if re.search(r"\bkal\b", clean(text)) else \
        {"action": "ask", "question": "Is it finished? Tap one, or type the date.", "buttons": (("Finished", "fin"), ("Not yet", "when")), "reason": "The day can be before or after today."}
    if kind == "blocked": return {"action": "blocked", "why": text.strip()[:200], "reason": "The project manager says the work is blocked."}
    if kind == "later":
        if when: return {"action": "move_date", "date": when.isoformat(), "reason": f"The project manager gave a new date, {db.nice(when.isoformat())}."}
        return {"action": "ask", "form": True, "question": "When will it be finished? Type a date, like 2 Jan.", "reason": "The work is not finished and no new date was given."}
    if kind == "finished" and when: done = when.isoformat()
    need = missing(photos, cert)
    if done and not need: return {"action": "ready", "date": done, "reason": "Photos, certificate and finish date are in."}
    if done or photos or cert or kind == "finished":
        question, buttons = next_question(photos, cert, done, name)
        return {"action": "ask", "question": question, "buttons": buttons, "date": done or "", "reason": f"Missing: {need if done else 'the finish date'}."}
    return {"action": "ask", "question": "Is it finished? Tap one, or type the new date.", "buttons": (("Finished", "fin"), ("Not yet", "when"), ("Blocked", "why")), "reason": "The reply was not clear."}
