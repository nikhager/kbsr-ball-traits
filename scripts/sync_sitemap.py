#!/usr/bin/env python3
"""Keep <lastmod> in site/sitemap.xml in step with "updated" in traits.json.

"updated" in site/data/traits.json is the one source of truth for when the
site's content last changed (the page footer shows it as "Last updated").
This script copies it into every <lastmod> in the sitemap, so search engines
see the same date. Never edit <lastmod> by hand.

Run from the repo root:
    python3 scripts/sync_sitemap.py          # rewrite <lastmod>
    python3 scripts/sync_sitemap.py --check  # exit 1 if it is stale (CI)
No dependencies.
"""
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRAITS = ROOT / "site" / "data" / "traits.json"
SITEMAP = ROOT / "site" / "sitemap.xml"
LASTMOD = re.compile(r"<lastmod>([^<]*)</lastmod>")


def main(argv):
    unknown = [a for a in argv if a != "--check"]
    if unknown:
        print(f"error: unknown argument(s) {unknown}; usage: sync_sitemap.py [--check]")
        return 2
    check = "--check" in argv

    try:
        updated = json.loads(TRAITS.read_text(encoding="utf-8")).get("updated", "")
        # fromisoformat alone also accepts "20261219", which isn't a valid sitemap date.
        if not isinstance(updated, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", updated):
            raise ValueError(f"got {updated!r}")
        date.fromisoformat(updated)
    except (OSError, ValueError, AttributeError, TypeError) as e:
        print(f"error: can't read a YYYY-MM-DD \"updated\" date from traits.json: {e}")
        return 1

    # newline="" keeps the file's line endings exactly as they are.
    try:
        with open(SITEMAP, encoding="utf-8", newline="") as f:
            xml = f.read()
    except OSError as e:
        print(f"error: can't read sitemap.xml: {e}")
        return 1
    urls = xml.count("<url>")
    stamps = LASTMOD.findall(xml)
    if urls == 0 or len(stamps) != urls:
        print(f"error: sitemap.xml must have one <lastmod> per <url>; found {urls} <url> and {len(stamps)} <lastmod>")
        return 1

    stale = [s for s in stamps if s != updated]
    if not stale:
        print(f"OK: sitemap lastmod matches traits.json ({updated})")
        return 0
    if check:
        print(f"error: sitemap lastmod is {', '.join(sorted(set(stale)))}, traits.json updated is {updated}")
        print("FAIL: run `python3 scripts/sync_sitemap.py` and commit site/sitemap.xml")
        return 1
    with open(SITEMAP, "w", encoding="utf-8", newline="") as f:
        f.write(LASTMOD.sub(f"<lastmod>{updated}</lastmod>", xml))
    print(f"updated: sitemap lastmod set to {updated}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
