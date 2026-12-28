"""Nothing secret or personal may be committed."""
import re, subprocess
from pathlib import Path
ROOT = Path(__file__).parent.parent

def test_no_secrets_or_data_in_git():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
    for f in filter(None, files):
        assert not re.search(r"(^|/)\.env$|\.db$|^photos/|^data/|^backups/", f), f
        path = ROOT / f
        if path.exists() and path.stat().st_size < 1_000_000:
            text = path.read_text(errors="ignore")
            assert not re.search(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b", text), f"bot token in {f}"
            assert not re.search(r"sk-ant-[A-Za-z0-9_-]{20,}|phc_[A-Za-z0-9]{30,}", text), f"API key in {f}"
