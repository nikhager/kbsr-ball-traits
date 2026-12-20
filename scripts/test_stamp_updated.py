#!/usr/bin/env python3
"""Tests for stamp_updated.py. Standard library only.

Run from the repo root: python3 -m unittest discover -s scripts

Each test builds a tiny git repo with site/ in a temp folder, copies the
scripts into it, and runs stamp_updated.py as a subprocess. The real repo is
never written.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
TODAY = datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
OLD = "2026-01-01"


def traits_text(updated, names=("Rising Strong",)):
    data = {"updated": updated, "collections": ["Nash"], "traits": [{"name": n} for n in names]}
    return json.dumps(data, indent=4, ensure_ascii=False) + "\n"


def sitemap(lastmod):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"    <url>\n        <loc>https://kbsrlab.com/</loc>\n        <lastmod>{lastmod}</lastmod>\n    </url>\n</urlset>\n"
    )


class Repo:
    """A committed repo whose traits.json says `updated`."""

    def __init__(self, updated):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        (self.root / "scripts").mkdir()
        for name in ("stamp_updated.py", "sync_sitemap.py"):
            shutil.copy(HERE / name, self.root / "scripts" / name)
        (self.root / "site" / "data").mkdir(parents=True)
        (self.root / "site" / "images" / "icons").mkdir(parents=True)
        (self.root / "site" / "images" / "icons" / "a-ii.webp").write_bytes(b"a")
        self.traits = self.root / "site" / "data" / "traits.json"
        self.traits.write_text(traits_text(updated), encoding="utf-8")
        self.sitemap = self.root / "site" / "sitemap.xml"
        self.sitemap.write_text(sitemap(updated), encoding="utf-8")
        self.git("init", "-q")
        self.commit("base")

    def git(self, *args):
        subprocess.run(
            ["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
            check=True, capture_output=True,
        )

    def commit(self, msg):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)

    def run(self, *args, event=None):
        script = self.root / "scripts" / "stamp_updated.py"
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_EVENT_NAME"}
        if event:
            env["GITHUB_EVENT_NAME"] = event
        p = subprocess.run([sys.executable, "-I", str(script), *args], capture_output=True, text=True, env=env)
        return p.returncode, p.stdout + p.stderr

    def updated(self):
        return json.loads(self.traits.read_text(encoding="utf-8"))["updated"]

    def close(self):
        self.dir.cleanup()


class StampUpdatedTests(unittest.TestCase):
    def repo(self, updated=OLD):
        r = Repo(updated)
        self.addCleanup(r.close)
        return r

    # --hook

    def test_hook_stamps_today_and_syncs_sitemap_when_data_changes(self):
        r = self.repo()
        r.traits.write_text(traits_text(OLD, ("Rising Strong", "Clutch Player")), encoding="utf-8")
        code, out = r.run("--hook")
        self.assertEqual(code, 0, out)
        self.assertEqual(r.traits.read_text(encoding="utf-8"), traits_text(TODAY, ("Rising Strong", "Clutch Player")))
        self.assertIn(f"<lastmod>{TODAY}</lastmod>", r.sitemap.read_text(encoding="utf-8"))
        note = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn(TODAY, note)
        self.assertIn("Sitemap", note)

    def test_hook_stamps_when_an_icon_is_added(self):
        r = self.repo()
        (r.root / "site" / "images" / "icons" / "b-iii.webp").write_bytes(b"b")
        r.run("--hook")
        self.assertEqual(r.updated(), TODAY)

    def test_hook_stamps_when_an_icon_is_replaced(self):
        r = self.repo()
        (r.root / "site" / "images" / "icons" / "a-ii.webp").write_bytes(b"undimmed")
        r.run("--hook")
        self.assertEqual(r.updated(), TODAY)

    def test_hook_is_silent_without_content_changes(self):
        r = self.repo()
        code, out = r.run("--hook")
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(r.updated(), OLD)

    def test_hook_never_moves_the_date_backward(self):
        r = self.repo("2999-01-01")
        r.traits.write_text(traits_text("2999-01-01", ("X",)), encoding="utf-8")
        r.run("--hook")
        self.assertEqual(r.updated(), "2999-01-01")

    def test_hook_never_fails_on_broken_json(self):
        r = self.repo()
        r.traits.write_text('{"updated": "2026-01-01", "traits": [', encoding="utf-8")
        code, out = r.run("--hook")
        self.assertEqual((code, out), (0, ""))

    # --check

    def test_check_passes_without_content_changes(self):
        r = self.repo()
        r.git("commit", "-q", "--allow-empty", "-m", "docs only")
        code, out = r.run("--check", "HEAD~1")
        self.assertEqual(code, 0, out)

    def test_check_fails_when_data_changes_but_date_does_not(self):
        r = self.repo()
        r.traits.write_text(traits_text(OLD, ("X",)), encoding="utf-8")
        r.commit("forgot the date")
        code, out = r.run("--check", "HEAD~1")
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL", out)

    def test_check_fails_when_an_icon_changes_but_date_does_not(self):
        r = self.repo()
        (r.root / "site" / "images" / "icons" / "b-iii.webp").write_bytes(b"b")
        r.commit("icon only")
        code, out = r.run("--check", "HEAD~1")
        self.assertEqual(code, 1, out)

    def test_check_passes_when_date_moves_forward(self):
        r = self.repo()
        r.traits.write_text(traits_text("2026-01-02", ("X",)), encoding="utf-8")
        r.commit("data")
        code, out = r.run("--check", "HEAD~1")
        self.assertEqual(code, 0, out)

    def test_check_passes_for_second_data_change_on_the_same_day(self):
        r = self.repo(TODAY)
        r.traits.write_text(traits_text(TODAY, ("X",)), encoding="utf-8")
        r.commit("second PR today")
        code, out = r.run("--check", "HEAD~1")
        self.assertEqual(code, 0, out)

    def test_push_to_main_passes_for_a_pr_checked_yesterday(self):
        # Two PRs both stamped OLD; the second merges a day later.
        r = self.repo()
        r.traits.write_text(traits_text(OLD, ("X",)), encoding="utf-8")
        r.commit("second PR merged next day")
        self.assertEqual(r.run("--check", "HEAD~1")[0], 1)
        code, out = r.run("--check", "HEAD~1", event="push")
        self.assertEqual(code, 0, out)

    def test_push_to_main_fails_when_date_moves_backward(self):
        r = self.repo()
        r.traits.write_text(traits_text("2025-12-31", ("X",)), encoding="utf-8")
        r.commit("backward")
        code, out = r.run("--check", "HEAD~1", event="push")
        self.assertEqual(code, 1, out)

    def test_push_to_main_fails_on_a_future_date(self):
        r = self.repo()
        r.traits.write_text(traits_text("2999-01-01", ("X",)), encoding="utf-8")
        r.commit("future")
        code, out = r.run("--check", "HEAD~1", event="push")
        self.assertEqual(code, 1, out)

    def test_check_fails_on_a_future_date(self):
        r = self.repo()
        r.traits.write_text(traits_text("2999-01-01", ("X",)), encoding="utf-8")
        r.commit("future")
        code, out = r.run("--check", "HEAD~1")
        self.assertEqual(code, 1, out)

    def test_check_fails_on_an_unknown_base(self):
        r = self.repo()
        code, out = r.run("--check", "no-such-ref")
        self.assertEqual(code, 1, out)

    def test_bad_arguments(self):
        r = self.repo()
        for args in ((), ("--check",), ("--hook", "--check", "HEAD"), ("--nope",)):
            code, _ = r.run(*args)
            self.assertEqual(code, 2, args)


if __name__ == "__main__":
    unittest.main()
