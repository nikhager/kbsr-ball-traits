#!/usr/bin/env python3
"""Keep <lastmod> in site/sitemap.xml in step with "updated" in traits.json.

"updated" in site/data/traits.json is the one source of truth for when the
site's content last changed (the page footer shows it as "Last updated").
This script copies it into every <lastmod> in the sitemap, so search engines
see the same date. Never edit <lastmod> by hand.

Run from the repo root:
    python3 scripts/sync_sitemap.py          # rewrite <lastmod>
    python3 scripts/sync_sitemap.py --check  # exit 1 if it is stale (CI)
    python3 scripts/sync_sitemap.py --hook   # Claude Code hook (see below)
No dependencies.

--hook is for the PostToolUse hook in .claude/settings.json, which runs it
after Claude edits files, so nobody has to remember the sync. It rewrites a
stale sitemap like the plain run, but only while traits.json has uncommitted
changes (so a git checkout of an older branch doesn't dirty the sitemap),
prints nothing unless it changed the file,
then tells Claude (as hook JSON) to commit site/sitemap.xml. It always exits
0 so a half-finished edit to traits.json never blocks Claude; CI's --check
is still the backstop.
"""
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRAITS = ROOT / "site" / "data" / "traits.json"
SITEMAP = ROOT / "site" / "sitemap.xml"
LASTMOD = re.compile(r"<lastmod>([^<]*)</lastmod>")


def main(argv):
    unknown = [a for a in argv if a not in ("--check", "--hook")]
    if unknown or len(argv) > 1:
        print(f"error: unknown argument(s) {argv}; usage: sync_sitemap.py [--check | --hook]")
        return 2
    if "--hook" in argv:
        if not traits_edited():
            return 0
        lines = []
        try:
            sync(check=False, out=lines.append)
        except Exception:  # never block Claude; CI's --check still catches problems
            return 0
        changed = [ln for ln in lines if ln.startswith("updated:")]
        if changed:
            note = f"{changed[0][len('updated: '):]} (from traits.json). Commit site/sitemap.xml together with traits.json."
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": note}}))
        return 0
    return sync(check="--check" in argv, out=print)


def traits_edited():
    """True if traits.json differs from HEAD, or if git can't tell (not a repo)."""
    try:
        p = subprocess.run(
            ["git", "-C", str(ROOT), "diff", "--quiet", "HEAD", "--", "site/data/traits.json"],
            capture_output=True,
        )
    except OSError:
        return True
    return p.returncode != 0


def sync(check, out):
    try:
        updated = json.loads(TRAITS.read_text(encoding="utf-8")).get("updated", "")
        # fromisoformat alone also accepts "20261219", which isn't a valid sitemap date.
        if not isinstance(updated, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", updated):
            raise ValueError(f"got {updated!r}")
        date.fromisoformat(updated)
    except (OSError, ValueError, AttributeError, TypeError) as e:
        out(f"error: can't read a YYYY-MM-DD \"updated\" date from traits.json: {e}")
        return 1

    # newline="" keeps the file's line endings exactly as they are.
    try:
        with open(SITEMAP, encoding="utf-8", newline="") as f:
            xml = f.read()
    except OSError as e:
        out(f"error: can't read sitemap.xml: {e}")
        return 1
    urls = xml.count("<url>")
    stamps = LASTMOD.findall(xml)
    if urls == 0 or len(stamps) != urls:
        out(f"error: sitemap.xml must have one <lastmod> per <url>; found {urls} <url> and {len(stamps)} <lastmod>")
        return 1

    stale = [s for s in stamps if s != updated]
    if not stale:
        out(f"OK: sitemap lastmod matches traits.json ({updated})")
        return 0
    if check:
        out(f"error: sitemap lastmod is {', '.join(sorted(set(stale)))}, traits.json updated is {updated}")
        out("FAIL: run `python3 scripts/sync_sitemap.py` and commit site/sitemap.xml")
        return 1
    with open(SITEMAP, "w", encoding="utf-8", newline="") as f:
        f.write(LASTMOD.sub(f"<lastmod>{updated}</lastmod>", xml))
    out(f"updated: sitemap lastmod set to {updated}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
