"""A serious dashboard: line icons only, no emojis anywhere in what the page shows."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿⏩-⏺️]")


def test_no_emojis_on_the_page():
    found = [
        f"{path.name}:{number}: {line.strip()}"
        for path in sorted(ROOT.glob("*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if EMOJI.search(line)
    ]
    assert not found, "use a Material Symbols name instead of an emoji:\n" + "\n".join(found)
