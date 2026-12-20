#!/usr/bin/env python3
"""Keep "updated" in traits.json current whenever the site's content changes.

"updated" at the top of site/data/traits.json is the one source of truth for
when the content last changed: the page footer shows it as "Last updated", and
scripts/sync_sitemap.py copies it into the sitemap. Content means the trait
data (everything in traits.json except "updated" itself) and the tier icons in
site/images/icons/. Dates are the owner's time zone, America/Los_Angeles.

Run from the repo root:
    python3 scripts/stamp_updated.py --hook        # Claude Code hook (see below)
    python3 scripts/stamp_updated.py --check BASE  # CI: exit 1 if content changed
                                                   # since git ref BASE but
                                                   # "updated" wasn't moved on
No dependencies.

--hook is for the PostToolUse hook in .claude/settings.json, which runs after
Claude edits files. If the content differs from HEAD (committed or not) and
"updated" is older than today, it sets "updated" to today, then runs
sync_sitemap.py --hook so the sitemap follows. It prints one line of hook JSON
only when it changed something, and always exits 0 so a half-finished edit
never blocks Claude; CI's --check is the backstop.

--check passes when the content is unchanged since BASE, or "updated" is
today or later than BASE's (two data PRs merged on the same day both keep
today's date), and fails when "updated" is in the future. On a push to main
(GITHUB_EVENT_NAME=push) it only fails when "updated" is behind BASE's or in
the future: the PR's own check already ran, and a PR checked green one day and
merged the next must not turn main red.

The hook only rewrites "updated" when it is the first key of traits.json (as
it always has been); otherwise it leaves the file alone and CI still catches a
stale date.
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRAITS_PATH = "site/data/traits.json"
ICONS_PATH = "site/images/icons"
TRAITS = ROOT / TRAITS_PATH
# "updated" is the first key of the file; anchor there so no nested key matches.
UPDATED = re.compile(r'\A(\{\s*"updated"\s*:\s*")([^"]*)(")')
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def today():
    from zoneinfo import ZoneInfo  # raises if the system has no tz database
    return datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()


def git(*args):
    p = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip() or f"git {' '.join(args)} failed")
    return p.stdout


def without_updated(text):
    data = json.loads(text)
    data.pop("updated", None)
    return data


def content_changed(base):
    """True if trait data or icons differ between git ref `base` and the working tree."""
    old = without_updated(git("show", f"{base}:{TRAITS_PATH}"))
    new = without_updated(TRAITS.read_text(encoding="utf-8"))
    if old != new:
        return True
    if git("diff", "--name-only", base, "--", ICONS_PATH).strip():
        return True
    return bool(git("ls-files", "--others", "--exclude-standard", "--", ICONS_PATH).strip())


def hook():
    notes = []
    try:
        text = TRAITS.read_text(encoding="utf-8")
        m = UPDATED.match(text)
        now = today()
        if m and m.group(2) < now and content_changed("HEAD"):
            # Rewrite only the date so the rest of the file keeps its exact format.
            with open(TRAITS, "w", encoding="utf-8", newline="") as f:
                f.write(UPDATED.sub(rf"\g<1>{now}\g<3>", text, count=1))
            notes.append(f'traits.json "updated" set to {now} because the content changed.')
    except Exception:  # never block Claude; CI's --check still catches problems
        pass
    try:
        p = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "sync_sitemap.py"), "--hook"],
            capture_output=True, text=True, timeout=8,
        )
        if p.stdout.strip():
            notes.append("Sitemap: " + json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"])
    except Exception:
        pass
    if notes:
        note = " ".join(notes)
        if "Sitemap:" not in note:
            note += " Commit traits.json with the data change."
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": note}}))
    return 0


def check(base):
    try:
        if not content_changed(base):
            print(f"OK: no content changes since {base}")
            return 0
        new = json.loads(TRAITS.read_text(encoding="utf-8")).get("updated", "")
        old = json.loads(git("show", f"{base}:{TRAITS_PATH}")).get("updated", "")
        now = today()
    except Exception as e:
        print(f"error: can't compare with {base}: {e}")
        return 1
    if not isinstance(new, str) or not DATE.fullmatch(new):
        print(f'error: "updated" in traits.json must be YYYY-MM-DD, got {new!r}')
        return 1
    if new > now:
        print(f'error: "updated" is {new}, which is after today ({now}, America/Los_Angeles)')
        return 1
    if not isinstance(old, str):
        old = ""
    if os.environ.get("GITHUB_EVENT_NAME") == "push" and new >= old:
        print(f'OK: "updated" is {new}, not behind {base} ({old})')
        return 0
    if new == now or new > old:
        print(f'OK: content changed and "updated" is {new}')
        return 0
    print(f'error: trait data or icons changed since {base}, but "updated" is still {new}')
    print(f'FAIL: set "updated" in {TRAITS_PATH} to today ({now}), then run `python3 scripts/sync_sitemap.py`')
    return 1


def main(argv):
    if argv == ["--hook"]:
        return hook()
    if len(argv) == 2 and argv[0] == "--check":
        return check(argv[1])
    print(f"error: bad arguments {argv}; usage: stamp_updated.py --hook | --check BASE")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
