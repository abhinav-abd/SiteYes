"""The usual stages of a construction-linked plan, and what differs between them: the photos, whether the work goes flat by flat,
and whether the project manager has anything to confirm. Any other stage name works too."""
import re

SLAB = "the whole floor, two close-ups and the building from outside"
# kind: (words in the stage's name, the four photos to ask for, a short label for each photo)
KINDS = {
    "money": (r"\bbooking|\bagreement|\ballotment|\bregist|\btoken\b|\bapplication", "", ()),
    "slab": (r"\bslab|\bcasting|\brcc\b", SLAB, ("Whole floor", "Close-up 1", "Close-up 2", "Building from outside")),
    "inside": (r"\bfloorings?\b|\btil(es?|ing)|\bpaint|\bdoor|\bwindow|\bfitting|\bfixture|\bsanitary|\bkitchen|\bfinishing", "the floor, the walls, a door or window, and the bathroom or kitchen", ("Floor", "Walls", "Door or window", "Bathroom or kitchen")),
    "services": (r"\bplumb|\bpip(e|ing)|\belectric|\bwir(e|ing)|\bdrain|\bfire\b|\blifts?\b|\belevator|\bmep\b|\bduct", "the main line or panel, two close-ups and the area around it", ("Main line or panel", "Close-up 1", "Close-up 2", "Area around it")),
    "walls": (r"\bwalls?\b|\bwalling|\bbrick|\bblock ?work|\bmasonry|\bplaster|\bwaterproof", "one full wall, two close-ups and the building from outside", ("Full wall", "Close-up 1", "Close-up 2", "Building from outside")),
    "base": (r"\bexcavat|\bfoundation|\bfooting|\bpil(es?|ing)\b|\braft\b|\bplinth|\bstilt|\bbasement|\bpodium|\bparking", "the whole level, two close-ups and the site from outside", ("Whole level", "Close-up 1", "Close-up 2", "Site from outside")),
    "outside": (r"\boutside|\bexternal|\broads?\b|\bgarden|\blandscap|\bgates?\b|\bcompound|\bpossession|\bhand ?over|\boccupa|\boc\b", "the entrance, the road, the open area and the whole building", ("Entrance", "Road", "Open area", "Whole building")),
}
OTHER = ("the finished work from four sides", ("Photo 1", "Photo 2", "Photo 3", "Photo 4"))

def kind(name): return next((k for k, (words, *_) in KINDS.items() if re.search(words, name or "", re.I)), "slab" if re.search(r"\bfloor\b", name or "", re.I) else None)
def on_site(name): return kind(name) != "money"
def photos(name): return KINDS[kind(name)][1] if kind(name) else OTHER[0]
def labels(name): return KINDS[kind(name)][2] if kind(name) else OTHER[1]

NO_SITE_WORK = "no work on site to confirm, so your CRM handles it"

def wrong_flats(text):
    """What is wrong with typed flat numbers, or None. flats() skips what it cannot read, which is right for Excel but hides a typing mistake."""
    bits, count = [b.strip() for b in re.split(r"[,;/&\n]|\band\b", str(text or "")) if b.strip()], 0
    for bit in bits:
        b = re.sub(r"^(flats?|units?|nos?\.?)\s*", "", bit, flags=re.I)
        if m := re.fullmatch(r"([A-Za-z]?-?)(\d{1,5})\s*(?:-|to|–)\s*\1?(\d{1,5})", b):
            if not int(m[2]) < int(m[3]): return f"Check {bit}. The smaller flat number comes first, like 401-404."
            count += int(m[3]) - int(m[2]) + 1
        elif re.fullmatch(r"(?=.*\d)[A-Za-z0-9-]{1,10}", b): count += 1
        else: return f"Check {bit}. Flat numbers look like 401-404 or 401, 402."
    if count > 60: return "That is more than 60 flats. Split them into two stages."
    if len(flats(text)) < 2: return "Type at least two flat numbers, like 401-404, or leave it empty."

def flats(text):
    """"401-404" or "401, 402 and 403" as a list. One bare number is a count, not a flat."""
    out = []
    for bit in re.split(r"[,;/&\n]|\band\b", str(text or "")):
        bit = re.sub(r"^(flats?|units?|nos?\.?)\s*", "", bit.strip(), flags=re.I)
        if m := re.fullmatch(r"([A-Za-z]?-?)(\d{1,5})\s*(?:-|to|–)\s*\1?(\d{1,5})", bit):
            a, b = int(m[2]), int(m[3])
            if a < b <= a + 60: out += [f"{m[1]}{n}" for n in range(a, b + 1)]
        elif re.fullmatch(r"[A-Za-z0-9-]{1,10}", bit): out.append(bit.upper())
    out = list(dict.fromkeys(out))[:60]
    return out if len(out) > 1 else []
