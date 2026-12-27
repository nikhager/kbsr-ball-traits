#!/usr/bin/env python3
"""Hash screenshots, catch repeats and build KBSR Image Log rows.

    python3 scripts/image_log.py start FILE... --log L > batch.json
    # fill in name, shows, extracted and folder; upload; fill in drive_id
    python3 scripts/image_log.py rows batch.json --log L --date YYYY-MM-DD

L is a JSON file {"values": [[...], ...]} holding the Images tab, header row
included. `start` leaves out files already logged and says so on stderr. `rows`
re-hashes every file and refuses the whole batch if anything is missing, changed
or already logged. Nothing here uploads or writes to a sheet. No dependencies.
"""
import argparse
import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

NAME = re.compile(r"[a-z0-9][a-z0-9-]*(_[A-Za-z0-9-]+)*\.(png|jpg|jpeg|webp)")
DRIVE_ID = re.compile(r"[A-Za-z0-9_-]{20,}")
FILL_IN = ("name", "folder", "shows", "extracted", "drive_id")


class InputError(Exception):
    """The input can't be used; the message says what to fix."""


def sha256(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError as e:
        raise InputError(str(e)) from e


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise InputError(f"{path}: {e}") from e


def logged(path):
    """({sha: file name}, {(folder, file name)}) already in the Image Log."""
    data = load(path)
    values = data.get("values") if isinstance(data, dict) else None
    if not values:
        raise InputError(f'{path}: expected {{"values": [[...]]}} with a header row')
    try:
        name, folder, sha = (values[0].index(c) for c in ("File", "Folder", "SHA-256 (original)"))
    except ValueError as e:
        raise InputError(f"{path}: missing column: {e}") from e
    rows = [r + [""] * (len(values[0]) - len(r)) for r in values[1:]]
    return {r[sha].lower(): r[name] for r in rows if r[sha]}, {(r[folder], r[name]) for r in rows if r[name]}


def start(files, log):
    known, _ = logged(log)
    batch, skipped = [], []
    for path in files:
        digest = sha256(path)
        if digest in known:
            skipped.append(f"{path}: already logged as {known[digest]}")
            continue
        known[digest] = str(path)
        full = str(Path(path).resolve())
        batch.append({"path": full, "sha256": digest, "upload": f"sha256:{digest}:{full}",
                      **dict.fromkeys(FILL_IN, ""), "notes": ""})
    return batch, skipped


def build_rows(batch, log, date):
    try:
        datetime.date.fromisoformat(date)
    except ValueError as e:
        raise InputError(f"--date: {e}") from e
    if not isinstance(batch, list) or not batch:
        raise InputError("batch must be a non-empty JSON list")
    known, names = logged(log)
    rows, errors, ids = [], [], set()
    for n, item in enumerate(batch, start=1):
        where = f"image {n} ({item.get('name') or item.get('path') or '?'})"
        blank = [k for k in ("path", "sha256", *FILL_IN) if not item.get(k)]
        if blank:
            errors.append(f"{where}: fill in {', '.join(blank)}")
            continue
        digest = sha256(item["path"])
        if digest != item["sha256"]:
            errors.append(f"{where}: the file changed since it was hashed")
        if digest in known:
            errors.append(f"{where}: already logged as {known[digest]}")
        if not NAME.fullmatch(item["name"]):
            errors.append(f"{where}: name must look like bond_kise_some-bond_talent.png")
        if (item["folder"], item["name"]) in names:
            errors.append(f"{where}: that name is already used in {item['folder']}")
        if not DRIVE_ID.fullmatch(item["drive_id"]):
            errors.append(f"{where}: drive_id should be the bare file ID, not a link")
        if item["drive_id"] in ids:
            errors.append(f"{where}: drive_id is used twice in this batch")
        known[digest] = item["name"]
        names.add((item["folder"], item["name"]))
        ids.add(item["drive_id"])
        # The leading apostrophe keeps an all-digit or 1e5-style hash as text.
        rows.append([item["name"], f"https://drive.google.com/file/d/{item['drive_id']}/view", item["folder"], date,
                     date, item["shows"], item["extracted"], "'" + digest, "No", "", "original", "", False, "",
                     item.get("notes", "")])
    if errors:
        raise InputError("\n".join(errors))
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("start")
    s.add_argument("files", nargs="+")
    r = sub.add_parser("rows")
    r.add_argument("batch")
    r.add_argument("--date", required=True)
    for c in (s, r):
        c.add_argument("--log", required=True)
    args = p.parse_args(argv)
    try:
        if args.command == "start":
            batch, skipped = start(args.files, args.log)
            for line in skipped:
                print(f"skipped: {line}", file=sys.stderr)
            print(json.dumps(batch, indent=4, ensure_ascii=False))
        else:
            print(json.dumps(build_rows(load(args.batch), args.log, args.date), ensure_ascii=False))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
