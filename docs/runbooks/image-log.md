# Runbook: image log

Use this for every batch of screenshots that gets kept. The tool is `scripts/image_log.py`. It catches exact repeats and builds the log rows, so hashes and links are never typed by hand.

1. **Export** the log's Images tab, header row included, as `log.json` in a folder **outside this repo** (it's public).
2. **Hash first**, before anything else touches the files:

   ```
   python3 scripts/image_log.py start *.png --log log.json > batch.json
   ```

   Files that are already logged are left out and named on stderr.
3. **Fill in** `name`, `folder`, `shows` and `extracted` for each image; `notes` is optional. Match each name to what the picture shows, not to the order of the files. Names are lowercase with hyphens inside a part and underscores between parts: `bond_kise_some-bond_talent.png`.
4. **Upload** each file under its `name` and put the new file's ID in `drive_id`. The `upload` value is the file reference Claude's Drive connector takes.
5. **Build the rows** and append them to the Images tab:

   ```
   python3 scripts/image_log.py rows batch.json --log log.json --date 2026-01-02
   ```

   It prints all the rows, or none and the reasons.

It can't see near-duplicates (the same screen taken twice). Judge those by eye: if a picture shows nothing new, don't keep it.
