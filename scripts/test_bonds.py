#!/usr/bin/env python3
"""Tests for bonds.py, on made-up players. Standard library only.

Run from the repo root: python3 -m unittest discover -s scripts
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bonds  # noqa: E402

ROSTER = [["Player", "Owned", "Talent %", "Awakening"],
          ["Ace", "Yes", "53", "0"], ["SP Ace", "Yes", "100", "2"], ["Big", "Yes", "27", "6"],
          ["New", "No", "", ""], ["Blank", "Yes", "100", ""]]
TALENT = ["REB+1", "Pass+1", "REB+1", "REB+1", "Pass+2", "REB+2"]
AWAKE = ["Dunk Hit+0.75%", "Block Height+0.05"] * 3


def spec(**changes):
    return {"group": "Duo", "type": "Talent", "members": ["Ace", "Big"], "owner": "Ace", "tiers": TALENT, **changes}


class Bonds(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, name, data):
        path = self.dir / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def run_cli(self, *args, sheet=(), roster=ROSTER):
        files = ["--bonds", self.write("b.json", {"values": [bonds.HEADER, *sheet]}),
                 "--roster", self.write("r.json", {"values": roster})]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = bonds.main([*args, *files])
        return code, out.getvalue(), err.getvalue()

    def rows(self, *specs, sheet=()):
        return self.run_cli("rows", self.write("s.json", list(specs)), sheet=sheet)

    def built(self, *specs):
        code, out, err = self.rows(*specs)
        self.assertEqual(code, 0, err)
        # The sheet drops the apostrophe that marks a cell as text.
        return [[str(c).lstrip("'") for c in row] for row in json.loads(out)]

    def test_builds_a_talent_row(self):
        row = json.loads(self.rows(spec())[1])[0]
        self.assertEqual(row[11:14], ["REB+3, Pass+3 (100%: REB+5)", "'20%", "Big 27%"])
        self.assertEqual(len(row), len(bonds.HEADER))

    def test_builds_an_awakening_row(self):
        row = self.built(spec(type="Awakening", members=["SP Ace", "Big"], owner="SP Ace", tiers=AWAKE))[0]
        self.assertEqual(row[11:14], ["Dunk Hit+2.25%, Block Height+0.15", "A2", "SP Ace A2"])

    def test_locked_none_and_unlogged_levels(self):
        locked = self.built(spec(members=["Ace", "New"]))[0]
        self.assertEqual(locked[12:14], ["Locked", "New (not owned)"])
        none = self.built(spec(type="Awakening", members=["Ace", "Blank"], tiers=AWAKE))[0]
        self.assertEqual(none[12], "None")
        unknown = self.built(spec(type="Awakening", members=["Big", "Blank"], owner="Big", tiers=AWAKE))[0]
        self.assertEqual(unknown[12:14], ["?", "Not logged: Blank"])

    def test_tier_boundaries(self):
        for value, count in ((0, 1), (9, 1), (10, 2), (49, 4), (50, 5), (99, 5), (100, 6)):
            self.assertEqual(bonds.tier_index("Talent", value), count, value)

    def test_rejects_likely_misreads(self):
        bad = {
            "not in the Roster": spec(members=["Ace", "Bgi"]),
            "is not a member": spec(owner="Blank"),
            "usual pattern": spec(tiers=["REB+1", "Pass+1", "REB+1", "Pass+1", "Pass+2", "REB+2"]),
            "expected 1, 1, 1, 1, 2, 2": spec(tiers=TALENT[:5] + ["REB+3"]),
            "amounts change": spec(type="Awakening", tiers=AWAKE[:4] + ["Dunk Hit+0.5%", AWAKE[5]]),
            "can't read bonus": spec(tiers=TALENT[:5] + ["REB 2"]),
            "expected 6": spec(tiers=TALENT[:5]),
            "expected Talent or Awakening": spec(type="talent"),
            "missing or unusable": {"group": "Duo"},
        }
        for message, item in bad.items():
            with self.subTest(message):
                code, out, err = self.rows(spec(group="Fine"), item)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(message, err)

    def test_rejects_a_bond_already_logged(self):
        self.assertIn("already logged", self.rows(spec(), sheet=self.built(spec()))[2])
        self.assertIn("already logged", self.rows(spec(), spec())[2])

    def test_audit_passes_what_rows_builds(self):
        sheet = self.built(spec(), spec(type="Awakening", tiers=AWAKE))
        code, out, _ = self.run_cli("audit", sheet=sheet)
        self.assertEqual((code, out), (0, "OK: 2 bonds, 0 error(s), 0 warning(s)\n"))

    def test_audit_finds_stale_and_edited_rows(self):
        good = self.built(spec())[0]
        changes = {12: ("50%", "Roster gives 20%"), 11: ("REB+9", "tiers add up to"), 2: ("3", "size is 3"),
                   4: ("Nobody", "is not a member")}
        for column, (value, message) in changes.items():
            with self.subTest(message):
                row = good[:column] + [value] + good[column + 1:]
                code, out, _ = self.run_cli("audit", sheet=[row])
                self.assertEqual(code, 1)
                self.assertIn(message, out)
        self.assertIn("logged twice", self.run_cli("audit", sheet=[good, good])[1])

    def test_audit_warns_about_old_numbers_without_mixing_up_names(self):
        row = self.built(spec(members=["SP Ace", "Ace"]))[0]
        row[13] = "SP Ace 100%, Ace 12%"
        out = self.run_cli("audit", sheet=[row])[1]
        self.assertIn("bottleneck says Ace 12, Roster says 53", out)
        self.assertNotIn("says SP Ace", out)

    def test_next_credits_the_owner_and_counts_skipped_tiers(self):
        sheet = self.built(spec())
        out = self.run_cli("next", "--player", "Big", sheet=sheet)[1]
        self.assertIn("1 tier(s) | Big, Talent 27% -> 30% | Ace: REB+1", out)
        self.assertIn("2 tier(s) | Big, Talent 27% -> 50% | Ace: REB+1, Pass+2", out)
        self.assertNotIn("100%", out)  # Ace is at 53%, so Big alone can't unlock it
        self.assertEqual(self.run_cli("next", "--player", "Ace", sheet=sheet)[1], "")

    def test_next_covers_pulls_and_copies(self):
        sheet = self.built(spec(members=["Ace", "New"]), spec(type="Awakening", tiers=AWAKE))
        out = self.run_cli("next", sheet=sheet)[1]
        self.assertIn("New, Pull | Ace: REB+1", out)
        self.assertIn("Ace, Awakening A0 -> A1 | Ace: Dunk Hit+0.75%", out)

    def test_next_refuses_a_sheet_that_fails_audit(self):
        row = self.built(spec())[0]
        row[12] = "50%"
        code, _, err = self.run_cli("next", sheet=[row])
        self.assertEqual(code, 2)
        self.assertIn("run audit first", err)

    def test_bad_exports_are_explained(self):
        cases = {"is listed twice": ROSTER + [ROSTER[1]], "not a whole number": [ROSTER[0], ["Ace", "Yes", "x", "0"]],
                 "missing column": [["Player"], ["Ace"]]}
        for message, roster in cases.items():
            with self.subTest(message):
                code, _, err = self.run_cli("audit", roster=roster)
                self.assertEqual(code, 2)
                self.assertIn(message, err)


if __name__ == "__main__":
    unittest.main()
