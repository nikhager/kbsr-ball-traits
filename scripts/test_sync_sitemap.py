#!/usr/bin/env python3
"""Tests for sync_sitemap.py. Standard library only.

Run from the repo root: python3 -m unittest discover -s scripts

Each test builds a tiny site/ in a temp folder, copies the script next to it,
and runs it as a subprocess. The real site/ is only read, never written.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "sync_sitemap.py"


def sitemap(*lastmods):
    urls = "".join(
        f"    <url>\n        <loc>https://kbsrlab.com/{i}</loc>\n        <lastmod>{d}</lastmod>\n    </url>\n"
        for i, d in enumerate(lastmods)
    )
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n'


class TempSite:
    def __init__(self, updated, xml):
        self.dir = tempfile.TemporaryDirectory()
        root = Path(self.dir.name)
        (root / "scripts").mkdir()
        shutil.copy(SCRIPT, root / "scripts" / SCRIPT.name)
        (root / "site" / "data").mkdir(parents=True)
        (root / "site" / "data" / "traits.json").write_text(json.dumps({"updated": updated}), encoding="utf-8")
        self.sitemap = root / "site" / "sitemap.xml"
        self.sitemap.write_text(xml, encoding="utf-8")
        self.script = root / "scripts" / SCRIPT.name

    def run(self, *args):
        p = subprocess.run([sys.executable, "-I", str(self.script), *args], capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def close(self):
        self.dir.cleanup()


class SyncSitemapTests(unittest.TestCase):
    def site(self, updated, xml):
        s = TempSite(updated, xml)
        self.addCleanup(s.close)
        return s

    def test_check_passes_when_dates_match(self):
        s = self.site("2026-12-19", sitemap("2026-12-19"))
        code, out = s.run("--check")
        self.assertEqual(code, 0, out)

    def test_check_fails_when_stale_and_leaves_file_alone(self):
        xml = sitemap("2026-12-01")
        s = self.site("2026-12-19", xml)
        code, out = s.run("--check")
        self.assertEqual(code, 1)
        self.assertIn("sync_sitemap.py", out)
        self.assertEqual(s.sitemap.read_text(encoding="utf-8"), xml)

    def test_rewrites_every_lastmod_and_nothing_else(self):
        s = self.site("2026-12-19", sitemap("2026-12-01", "2026-11-02"))
        code, out = s.run()
        self.assertEqual(code, 0, out)
        self.assertEqual(s.sitemap.read_text(encoding="utf-8"), sitemap("2026-12-19", "2026-12-19"))
        self.assertEqual(s.run("--check")[0], 0)

    def test_fails_when_a_url_has_no_lastmod(self):
        xml = sitemap("2026-12-19").replace("        <lastmod>2026-12-19</lastmod>\n", "")
        s = self.site("2026-12-19", xml)
        code, out = s.run("--check")
        self.assertEqual(code, 1)
        self.assertIn("one <lastmod> per <url>", out)

    def test_fails_on_bad_updated_date(self):
        s = self.site("Dec 19", sitemap("2026-12-19"))
        code, out = s.run("--check")
        self.assertEqual(code, 1)
        self.assertIn("YYYY-MM-DD", out)

    def test_fails_on_basic_format_date(self):
        s = self.site("20261219", sitemap("2026-12-19"))
        code, out = s.run("--check")
        self.assertEqual(code, 1)
        self.assertIn("YYYY-MM-DD", out)

    def test_fails_cleanly_when_sitemap_is_missing(self):
        s = self.site("2026-12-19", sitemap("2026-12-19"))
        s.sitemap.unlink()
        code, out = s.run("--check")
        self.assertEqual(code, 1)
        self.assertIn("can't read sitemap.xml", out)
        self.assertNotIn("Traceback", out)

    def test_hook_syncs_and_tells_claude_to_commit(self):
        s = self.site("2026-12-19", sitemap("2026-12-01"))
        code, out = s.run("--hook")
        self.assertEqual(code, 0, out)
        ctx = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(ctx["hookEventName"], "PostToolUse")
        self.assertIn("site/sitemap.xml", ctx["additionalContext"])
        self.assertEqual(s.sitemap.read_text(encoding="utf-8"), sitemap("2026-12-19"))

    def test_hook_is_silent_when_in_sync(self):
        s = self.site("2026-12-19", sitemap("2026-12-19"))
        self.assertEqual(s.run("--hook"), (0, ""))

    def test_hook_never_fails_on_bad_data(self):
        xml = sitemap("2026-12-01")
        s = self.site("Dec 19", xml)
        self.assertEqual(s.run("--hook"), (0, ""))
        self.assertEqual(s.sitemap.read_text(encoding="utf-8"), xml)

    def test_hook_leaves_committed_files_alone(self):
        # A git checkout of a branch whose committed sitemap is stale must not dirty it;
        # the hook only syncs while traits.json itself has uncommitted edits.
        s = self.site("2026-12-19", sitemap("2026-12-01"))
        root = s.sitemap.parent.parent
        git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(git + ["init", "-q"], check=True)
        subprocess.run(git + ["add", "-A"], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "x"], check=True)
        self.assertEqual(s.run("--hook"), (0, ""))
        self.assertEqual(s.sitemap.read_text(encoding="utf-8"), sitemap("2026-12-01"))
        (root / "site" / "data" / "traits.json").write_text(json.dumps({"updated": "2026-12-20"}), encoding="utf-8")
        code, out = s.run("--hook")
        self.assertIn("2026-12-20", out)
        self.assertEqual(s.sitemap.read_text(encoding="utf-8"), sitemap("2026-12-20"))

    def test_rejects_check_and_hook_together(self):
        s = self.site("2026-12-19", sitemap("2026-12-19"))
        self.assertEqual(s.run("--check", "--hook")[0], 2)

    def test_rejects_unknown_arguments(self):
        s = self.site("2026-12-19", sitemap("2026-12-19"))
        self.assertEqual(s.run("--fix")[0], 2)

    def test_real_site_is_in_sync(self):
        p = subprocess.run([sys.executable, "-I", str(SCRIPT), "--check"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
