#!/usr/bin/env python3
"""Tests for image_log.py. Standard library only.

Run from the repo root: python3 -m unittest discover -s scripts
"""
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import image_log  # noqa: E402

HEADER = ["File", "Drive link", "Folder", "Captured", "Logged", "Shows", "Extracted to", "SHA-256 (original)"]


class ImageLog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.a, self.b = self.dir / "a.png", self.dir / "b.png"
        self.a.write_bytes(b"one")
        self.b.write_bytes(b"two")
        self.log = self.write("log.json", {"values": [HEADER]})

    def write(self, name, data):
        path = self.dir / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def log_with(self, path, name="old.png", folder="F"):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        return self.write("log.json", {"values": [HEADER, [name, "", folder, "", "", "", "", digest]]})

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = image_log.main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def item(self, path, **changes):
        item = json.loads(self.run_cli("start", path, "--log", self.log)[1])[0]
        return {**item, "name": f"bond_ace_{path.stem}.png", "folder": "F", "shows": "x", "extracted": "y",
                "drive_id": path.stem * 25, **changes}

    def rows(self, *items, log=None, date="2026-01-02"):
        return self.run_cli("rows", self.write("batch.json", list(items)), "--log", log or self.log, "--date", date)

    def test_start_skips_logged_files_and_repeats(self):
        copy = self.dir / "copy.png"
        copy.write_bytes(b"two")
        code, out, err = self.run_cli("start", self.a, self.b, copy, "--log", self.log_with(self.a))
        self.assertEqual(code, 0)
        self.assertEqual([i["path"] for i in json.loads(out)], [str(self.b.resolve())])
        self.assertIn("already logged as old.png", err)
        self.assertIn("copy.png: already logged as", err)

    def test_rows_builds_one_row_per_image(self):
        code, out, err = self.rows(self.item(self.a), self.item(self.b))
        self.assertEqual(code, 0, err)
        rows = json.loads(out)
        self.assertEqual([len(r) for r in rows], [15, 15])
        self.assertEqual(rows[0][7], "'" + hashlib.sha256(b"one").hexdigest())
        self.assertEqual(rows[0][1], f"https://drive.google.com/file/d/{'a' * 25}/view")

    def test_one_bad_image_stops_the_batch(self):
        bad = {"fill in shows": {"shows": ""}, "name must look like": {"name": "Bad Name.png"},
               "bare file ID": {"drive_id": "https://drive.google.com/x"}, "changed since": {"sha256": "0" * 64},
               "used twice": {"drive_id": "a" * 25}, "name is already used": {"name": "bond_ace_a.png"}}
        for message, change in bad.items():
            with self.subTest(message):
                code, out, err = self.rows(self.item(self.a), self.item(self.b, **change))
                self.assertEqual((code, out), (2, ""))
                self.assertIn(message, err)

    def test_rows_rechecks_the_log(self):
        item = self.item(self.a)
        self.assertIn("already logged as old.png", self.rows(item, log=self.log_with(self.a))[2])
        taken = self.log_with(self.b, name="bond_ace_a.png")
        self.assertIn("name is already used in F", self.rows(item, log=taken)[2])

    def test_bad_input_is_explained(self):
        self.assertIn("--date", self.rows(self.item(self.a), date="27/12/2026")[2])
        self.assertIn("missing column", self.rows(self.item(self.a), log=self.write("x.json", {"values": [["File"]]}))[2])
        self.assertEqual(self.run_cli("start", self.dir / "gone.png", "--log", self.log)[0], 2)


if __name__ == "__main__":
    unittest.main()
