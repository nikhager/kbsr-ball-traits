# Runbook: player bonds

Use this when bond page screenshots come in, after a pull or upgrade, or to decide who to upgrade next. The tool is `scripts/bonds.py`.

## The rules it follows
- A bond pays only its **owner**: the player whose bond page it is on. The owner is usually listed first, but not always, so go by the page.
- A tier unlocks when **every** member reaches it: talent 0/10/20/30/50/100%, awakening A1 to A6.
- Nothing unlocks between 50% and 100% talent.

## 1. Export the sheet
Save the Roster and Bonds tabs, header row included, as `roster.json` and `bonds.json` in a folder **outside this repo** (it's public). The Sheets API's `values.get` result works as is. Export again after every change to the sheet.

## 2. Log new bonds
Update the Roster first if the screenshots show new levels, then export. Write what the screenshots show to `spec.json`, copying every number instead of filling in the usual pattern: the tool can only catch a misread if you typed what you saw.

```json
[
    {
        "group": "Example Duo",
        "type": "Talent",
        "members": ["Kise", "Kuroko"],
        "owner": "Kise",
        "tiers": ["REB+1", "Vertical+1", "REB+1", "REB+1", "Vertical+2", "REB+2"],
        "value": "Med",
        "notes": "",
        "screenshot": "bond_kise_example-duo_talent.png"
    }
]
```

- `type` is `Talent` or `Awakening`; log both. Member names must match the Roster exactly.
- If two players have a bond with the same name, add the owner: `Yosen Ace (Zone Mura)`.
- `value`, `notes` and `screenshot` are optional.

```
python3 scripts/bonds.py rows spec.json --bonds bonds.json --roster roster.json
```

It prints all the rows, or none and the reasons. Append the rows to the Bonds tab.

## 3. Check
```
python3 scripts/bonds.py audit --bonds bonds.json --roster roster.json
```

Run it on a fresh export after every change. It compares "Reached now", the totals and the members with the Roster, and exits 1 on an error. Fix the sheet, not the tool, unless a screenshot proves the game broke the pattern; then change the rule and its test together.

## 4. Decide what's next
```
python3 scripts/bonds.py next --bonds bonds.json --roster roster.json --player Kise
```

Leave out `--player` to rank everyone. Limits to keep in mind:
- It counts tiers, not how good they are. Weigh the stats and who gets played.
- It moves one player at a time, so it misses pairs that only pay off together.
- It ignores cost, and only knows bonds that are logged.
