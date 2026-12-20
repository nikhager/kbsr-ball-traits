<!-- Title: Conventional Commits, e.g. `feat(data): log Clutch Player II values` (it becomes the commit on main). -->

## What and why

<!-- Traits/collections added or corrected, and where the values came from (screenshot, form submission). -->

## Preview

<!-- Cloudflare preview link: https://<branch>.kbsr-ball-traits.pages.dev -->

## Review

- **Risk:** low / medium / high <!-- high = anything on the always-Nik list in CLAUDE.md -->
- **Kind:** Ship / Show / Ask <!-- Ask = waits for Nik; see "PRs, review and autonomy" in CLAUDE.md -->
- **code-reviewer:** LGTM / LGTM with nits / changes requested
- **Series:** <!-- e.g. "2 of 3, depends on #12", or delete -->

## Checklist

- [ ] Checks pass locally: `python3 scripts/validate_traits.py`, `python3 -m unittest discover -s scripts`, `node --test tests/*.test.mjs`
- [ ] If data or icons changed: `updated` in `site/data/traits.json` is today (America/Los_Angeles) and the sitemap is synced (Claude's hook does both; otherwise set it and run `python3 scripts/sync_sitemap.py`)
- [ ] Checked the preview build; new outside resources added to the CSP in `site/_headers`
- [ ] Ran `python3 scripts/version_assets.py` if `app.js` or `styles.css` changed (CI checks this)
- [ ] New icons are 96px WebP crops (icon crops only, no full screenshots)
- [ ] No secrets, personal emails, or Google Sheet/Doc IDs (the repo and its history are public)
- [ ] "KBSR Ball Build Planner" sheet (Traits tab) rebuilt from `traits.json`, if collections changed
