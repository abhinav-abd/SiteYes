"""The inside screens use four text sizes: 28 the status, 20 a title, 17 text and buttons, 15 small."""
import re
from pathlib import Path
import siteyes.door as door

HTML = (Path(door.__file__).parent / "static/app.html").read_text()
CSS = HTML + Path(door.__file__).read_text()


def test_only_four_text_sizes():
    css = re.sub(r"\.logo\{[^}]*\}|summary::after\{[^}]*\}|\.(units text|tag|towers em)\{[^}]*\}", "", CSS)   # the logo, the plus sign and the pictures
    found = set(re.findall(r"font-size:(\d+)px", css)) | set(re.findall(r"font:[^;}]*?(\d+)px", css))
    assert found <= {"28", "20", "17", "15"}, found


def test_tower_and_status_start_at_the_same_place():
    back = re.search(r"\.back\{display:grid;grid-template-columns:(\d+)px[^}]*gap:0 (\d+)px", HTML).groups()
    icon = re.search(r"\.ic\.big\{width:(\d+)px", HTML)[1]; gap = re.search(r"\.stat\{[^}]*gap:(\d+)px", HTML)[1]
    assert back == (icon, gap)
