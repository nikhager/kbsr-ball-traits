#!/usr/bin/env python3
"""Check, build and rank player bonds from exports of the KBSR Players sheet.

A bond pays its bonus only to its owner (the player whose bond page it is on),
and a tier unlocks only when every member reaches it: talent 0/10/20/30/50/100%
or awakening A1-A6.

    python3 scripts/bonds.py audit --bonds B --roster R        # exit 1 on errors
    python3 scripts/bonds.py rows SPEC --bonds B --roster R    # new sheet rows, as JSON
    python3 scripts/bonds.py next --bonds B --roster R [--player NAME]

B and R are JSON files {"values": [[...], ...]} holding the Bonds and Roster
tabs, header row included (what the Sheets API's values.get returns). SPEC is a
JSON list; docs/runbooks/bonds.md shows its format. Nothing here writes to a
sheet. No dependencies.
"""
import argparse
import json
import re
import sys

TALENT = (0, 10, 20, 30, 50, 100)
HEADER = ["Group", "Type", "Size", "Members", "Bonus goes to", "0% / A1", "10% / A2", "20% / A3", "30% / A4",
          "50% / A5", "100% / A6", "Total at 50% / A6", "Reached now", "Bottleneck", "Value (draft)", "Notes",
          "Screenshot"]
SHORT = (("Contest Resistance", "CR"), ("Reduce Chance Stolen", "Reduce Stolen"),
         ("Open 3PT Acc", "Open 3PT"), ("Open Mid-Range Acc", "Open Mid"))
BONUS = re.compile(r"(.+?)\+(\d+(?:\.\d+)?)(%?)")


class InputError(Exception):
    """The input can't be used; the message says what to fix."""


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise InputError(f"{path}: {e}") from e


def table(path, required):
    """Rows of a sheet export as dicts, keyed by header, with the sheet row number in "#"."""
    data = load(path)
    values = data.get("values") if isinstance(data, dict) else None
    if not values:
        raise InputError(f'{path}: expected {{"values": [[...]]}} with a header row')
    missing = [c for c in required if c not in values[0]]
    if missing:
        raise InputError(f"{path}: missing column(s) {missing}")
    rows = []
    for number, cells in enumerate(values[1:], start=2):
        if any(str(c).strip() for c in cells):
            row = {h: str(c).strip() for h, c in zip(values[0], list(cells) + [""] * len(values[0]))}
            rows.append({**row, "#": number})
    return rows


def level(text, top, where):
    """A talent or awakening cell as a number, or None when it's blank (not logged)."""
    if text == "":
        return None
    if not text.rstrip("%").isdigit() or int(text.rstrip("%")) > top:
        raise InputError(f"Roster {where}: {text!r} is not a whole number from 0 to {top}")
    return int(text.rstrip("%"))


def load_roster(path):
    roster = {}
    for r in table(path, ("Player", "Owned", "Talent %", "Awakening")):
        name = r["Player"]
        if name in roster:
            raise InputError(f"Roster row {r['#']}: {name} is listed twice")
        roster[name] = {"owned": r["Owned"] == "Yes", "Talent": level(r["Talent %"], 100, name),
                        "Awakening": level(r["Awakening"], 6, name)}
    return roster


def members_of(bond):
    return [m.strip() for m in bond["Members"].split(",")]


def tiers_of(bond):
    return [bond[h] for h in HEADER[5:11]]


def tier_index(kind, value):
    """How many tiers a level unlocks: talent 53 -> 5, awakening 2 -> 2."""
    return sum(value >= t for t in TALENT) if kind == "Talent" else value


def reached(kind, members, roster):
    """The "Reached now" cell, or None when an unlogged level could change it."""
    if any(not roster[m]["owned"] for m in members):
        return "Locked"
    levels = [roster[m][kind] for m in members]
    known = [tier_index(kind, v) for v in levels if v is not None]
    if None in levels and (not known or min(known) > 0):
        return None
    count = min(known)
    if count == 0:
        return "None"
    return f"{TALENT[count - 1]}%" if kind == "Talent" else f"A{count}"


def bottleneck(kind, members, roster):
    """Who holds back the next tier."""
    missing = [m for m in members if not roster[m]["owned"]]
    if missing:
        return ", ".join(f"{m} (not owned)" for m in missing)
    if any(roster[m][kind] is None for m in members):
        return "Not logged: " + ", ".join(m for m in members if roster[m][kind] is None)
    lowest = min(tier_index(kind, roster[m][kind]) for m in members)
    if lowest == 6:
        return "Complete"
    shown = (lambda v: f"{v}%") if kind == "Talent" else (lambda v: f"A{v}")
    return ", ".join(f"{m} {shown(roster[m][kind])}" for m in members
                     if tier_index(kind, roster[m][kind]) == lowest)


def parse_bonus(text):
    m = BONUS.fullmatch(text)
    if not m:
        raise ValueError(f"can't read bonus {text!r} (expected e.g. 'REB+1' or 'Dunk Hit+0.75%')")
    return m[1], float(m[2]), m[3]


def tier_problem(kind, tiers):
    """Every bond logged so far has the same shape, so a break in it is probably a misread."""
    try:
        parsed = [parse_bonus(t) for t in tiers]
    except ValueError as e:
        return str(e)
    stats = [p[0] for p in parsed]
    first, second = (0, 2, 3, 5) if kind == "Talent" else (0, 2, 4), (1, 4) if kind == "Talent" else (1, 3, 5)
    if len({stats[i] for i in first}) != 1 or len({stats[i] for i in second}) != 1 or stats[0] == stats[1]:
        return f"stats don't follow the usual pattern: {stats}"
    amounts = [p[1] for p in parsed]
    if kind == "Talent" and amounts != [1, 1, 1, 1, 2, 2]:
        return f"amounts are {amounts}, expected 1, 1, 1, 1, 2, 2"
    if kind == "Awakening" and any(len({parsed[i][1:] for i in idx}) != 1 for idx in (first, second)):
        return f"amounts change between tiers: {tiers}"
    return None


def add_up(tiers):
    totals = {}
    for stat, amount, unit in map(parse_bonus, tiers):
        totals[stat, unit] = totals.get((stat, unit), 0) + amount
    out = ", ".join(f"{stat}+{amount:g}{unit}" for (stat, unit), amount in totals.items())
    for long, short in SHORT:
        out = out.replace(long, short)
    return out


def total(kind, tiers):
    if kind == "Awakening":
        return add_up(tiers)
    main = add_up([tiers[i] for i in (0, 2, 3, 5)]).replace("Mid-Range", "Mid")
    return f"{add_up(tiers[:5])} (100%: {main})"


def check_bond(bond, roster):
    """Problems with a bond's own content, before looking at progress."""
    if bond["Type"] not in ("Talent", "Awakening"):
        return [f"type is {bond['Type']!r}, expected Talent or Awakening"]
    members = members_of(bond)
    problems = [f"{m!r} is not in the Roster" for m in members if m not in roster]
    if len(set(members)) != len(members):
        problems.append("a member is listed twice")
    if bond["Size"] != str(len(members)):
        problems.append(f"size is {bond['Size']}, but {len(members)} members are listed")
    if bond["Bonus goes to"] not in members:
        problems.append(f"owner {bond['Bonus goes to']!r} is not a member")
    bad = tier_problem(bond["Type"], tiers_of(bond))
    return problems + ([bad] if bad else [])


def label(bond):
    return f"{bond['Group']} ({bond['Type']})"


def stale_levels(bond, roster):
    """Levels quoted in the Bottleneck text that no longer match the Roster."""
    names = "|".join(re.escape(n) for n in sorted(roster, key=len, reverse=True))
    out = []
    for name, talent, awake in re.findall(rf"\b({names}) (?:(\d+)%|A(\d))", bond["Bottleneck"]):
        kind, said = ("Talent", talent) if talent else ("Awakening", awake)
        if roster[name][kind] != int(said):
            out.append(f"bottleneck says {name} {said}, Roster says {roster[name][kind]}")
    return out


def audit(bonds, roster):
    errors, warnings, seen = [], [], set()
    for b in bonds:
        where = f"row {b['#']} {label(b)}"
        if (b["Group"], b["Type"]) in seen:
            errors.append(f"{where}: logged twice")
        seen.add((b["Group"], b["Type"]))
        problems = check_bond(b, roster)
        errors += [f"{where}: {p}" for p in problems]
        if problems:
            continue
        now = reached(b["Type"], members_of(b), roster)
        if now is None:
            warnings.append(f"{where}: {bottleneck(b['Type'], members_of(b), roster)}")
        elif now != b["Reached now"]:
            errors.append(f"{where}: says {b['Reached now'] or 'blank'}, Roster gives {now}")
        want = total(b["Type"], tiers_of(b))
        if b["Total at 50% / A6"] != want:
            errors.append(f"{where}: total says {b['Total at 50% / A6']!r}, tiers add up to {want!r}")
        warnings += [f"{where}: {s}" for s in stale_levels(b, roster)]
    for group in sorted({g for g, _ in seen}):
        if len({k for g, k in seen if g == group}) < 2:
            warnings.append(f"{group}: only one of Talent/Awakening is logged")
    return errors, warnings


def build_rows(spec, bonds, roster):
    if not isinstance(spec, list) or not spec:
        raise InputError("SPEC must be a non-empty JSON list of bonds")
    logged = {(b["Group"], b["Type"]) for b in bonds}
    rows, errors = [], []
    for n, s in enumerate(spec, start=1):
        try:
            members, tiers = list(s["members"]), list(s["tiers"])
            bond = dict(zip(HEADER, [s["group"], s["type"], str(len(members)), ", ".join(members), s["owner"],
                                     *tiers]))
        except (KeyError, TypeError) as e:
            errors.append(f"bond {n}: missing or unusable field {e}")
            continue
        if len(tiers) != 6:
            errors.append(f"bond {n} {label(bond)}: has {len(tiers)} tiers, expected 6")
            continue
        problems = check_bond(bond, roster)
        if (bond["Group"], bond["Type"]) in logged:
            problems.append("already logged")
        logged.add((bond["Group"], bond["Type"]))
        errors += [f"bond {n} {label(bond)}: {p}" for p in problems]
        if not problems:
            kind = bond["Type"]
            now = reached(kind, members, roster) or "?"
            # A bare "50%" would be stored as the number 0.5, so force text.
            rows.append([bond[h] for h in HEADER[:11]] + [
                total(kind, tiers), "'" + now if now.endswith("%") else now, bottleneck(kind, members, roster),
                s.get("value", ""), s.get("notes", ""), s.get("screenshot", "")])
    if errors:
        raise InputError("\n".join(errors))
    return rows


def gains(player, kind, goal, bonds, roster):
    """{owner: [bonuses]} newly unlocked if only this player moves to goal (pulling them, if not owned)."""
    after = {**roster, player: {"owned": True, "Talent": 0, "Awakening": 0}}
    if roster[player]["owned"]:
        after[player] = {**roster[player], kind: goal}
    found = {}
    for b in bonds:
        members = members_of(b)
        if player not in members or (roster[player]["owned"] and b["Type"] != kind):
            continue
        was, now = (reached(b["Type"], members, r) for r in (roster, after))
        if was is None or now in (None, "None", "Locked"):
            continue
        marks = [f"{t}%" for t in TALENT] if b["Type"] == "Talent" else [f"A{n}" for n in range(1, 7)]
        start = marks.index(was) + 1 if was in marks else 0
        new = tiers_of(b)[start:marks.index(now) + 1]
        if new:
            found.setdefault(b["Bonus goes to"], []).extend(new)
    return found


def next_steps(bonds, roster, player=None):
    """(number of tiers, line) for each single step that unlocks something, best first."""
    steps = []
    for name, r in roster.items():
        if player and name != player:
            continue
        goals = [("Pull", "Talent", 0)] if not r["owned"] else []
        if r["owned"] and r["Talent"] is not None:
            goals += [(f"Talent {r['Talent']}% -> {t}%", "Talent", t) for t in TALENT if t > r["Talent"]]
        if r["owned"] and r["Awakening"] is not None and r["Awakening"] < 6:
            goals.append((f"Awakening A{r['Awakening']} -> A{r['Awakening'] + 1}", "Awakening", r["Awakening"] + 1))
        best = {"Talent": 0, "Awakening": 0}
        for what, kind, goal in goals:
            found = gains(name, kind, goal, bonds, roster)
            count = sum(map(len, found.values()))
            if count > best[kind]:  # going further has to unlock something more
                best[kind] = count
                text = "; ".join(f"{owner}: {add_up(b)}" for owner, b in found.items())
                steps.append((count, f"{name}, {what} | {text}"))
    return sorted(steps, key=lambda s: -s[0])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("audit", "rows", "next"):
        s = sub.add_parser(name)
        if name == "rows":
            s.add_argument("spec")
        s.add_argument("--bonds", required=True)
        s.add_argument("--roster", required=True)
        if name == "next":
            s.add_argument("--player")
    args = p.parse_args(argv)
    try:
        roster = load_roster(args.roster)
        bonds = table(args.bonds, HEADER)
        if args.command == "rows":
            print(json.dumps(build_rows(load(args.spec), bonds, roster), ensure_ascii=False))
            return 0
        errors, warnings = audit(bonds, roster)
        if args.command == "next":
            if errors:
                raise InputError("the Bonds tab doesn't pass audit, so a ranking could be wrong; run audit first")
            if args.player and args.player not in roster:
                raise InputError(f"{args.player!r} is not in the Roster")
            for count, line in next_steps(bonds, roster, args.player):
                print(f"{count:2} tier(s) | {line}")
            return 0
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    for w in warnings:
        print(f"warning: {w}")
    for e in errors:
        print(f"error: {e}")
    print(f"{'FAIL' if errors else 'OK'}: {len(bonds)} bonds, {len(errors)} error(s), {len(warnings)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
