# Media pipeline

Spec and decision record for getting game screenshots from a phone into storage and through logging, with as little manual work as possible (Dec 2026). Status: **proposed, not built.**

Nothing in this folder is published by Cloudflare Pages (only `site/` is). This doc describes the design only. Secrets, account IDs, Sheet/Doc IDs and full screenshots never go in this repo (see [Secrets](#secrets)).

## Problem

Screenshots are taken on an iPhone and logged by Claude into the trait database (`site/data/traits.json`), the owner's Ball Market, Image Log and planner sheets, and an image archive. The current path breaks down at volume:

- **Chat uploads** cap the number of attachments per message, so a 75-screenshot batch takes several rounds and manual tracking of what was sent.
- **Google Drive** uploads from the phone are slow. Claude's Drive connector returns only OCR text for images, not the pixels, so traits shown only as icons can't be identified and icons can't be cropped. The connector also can't move or rename files it didn't create, so filing stays manual.
- **Duplicates** (a failed upload retried, the same ball shot twice) are caught by hand.

## Goals

**Principle:** capture is manual (screenshots by hand, then one upload), and everything after the upload is automated. Once a raw screenshot is in storage, the back end classifies, logs, dedupes and files it without the owner sorting anything.

- **Phone-first:** pick any number of photos from the camera roll and upload in one go.
- **Hands-off logging:** new uploads get processed, logged, filed and deduped without the owner sorting anything.
- **Claude sees the real image**, so it can read icon-only traits and crop icons for the site.
- **Free:** stays inside free tiers, with an alert before anything could cost money.
- **Private by default:** full screenshots show player IDs and never become public. Only cropped icons are published.
- **Nothing is hard-deleted automatically.** Deletion is a folder the owner empties.

Out of scope for now: a public image CDN for the future wiki (this design leaves room for it), and editing images.

## Architecture

```mermaid
flowchart LR
    subgraph Phone
        CR[Camera roll]
        UP[Upload page<br/>Safari / home-screen app]
    end
    subgraph Cloudflare["Cloudflare (free tiers)"]
        ACC[Access login<br/>email code]
        UW[Upload Worker]
        D1[(D1: file index<br/>hash, key, status)]
        R2[(R2 bucket, private<br/>inbox/ archive/ to-delete/)]
        MW[Connector Worker<br/>MCP server + OAuth]
    end
    subgraph Claude
        RUN[Processing run<br/>scheduled or on request]
        SK[process-inbox skill<br/>= the SOP]
    end
    subgraph Outputs
        SH[Google Sheets<br/>Ball Market, Image Log, planner]
        GH[This repo<br/>traits.json + icons via PR]
    end

    CR --> UP --> ACC --> UW
    UW -->|check hash| D1
    UW -->|put new files| R2
    RUN --> SK
    RUN <-->|list, view, move| MW
    MW <--> R2
    MW <--> D1
    RUN --> SH
    RUN --> GH
```

## Components

| Component | What it is | Free-tier fit |
|---|---|---|
| **R2 bucket** (`kbsr-media`, private) | Object storage for every screenshot. Folder layout below. | 10 GB-month, 1M writes, 10M reads per month, free egress. About 7,000 screenshots at ~1.4 MB. |
| **D1 database** | One table indexing every file: SHA-256, R2 key, original filename, upload time, status, what it was logged as. Upload-time dedupe and the Image Log's source of truth for hashes. | Free tier is far above a few thousand rows. Verify current limits at build time. |
| **Upload page + Upload Worker** | A small static page served by a Worker. Hashes each photo in the browser (Web Crypto), asks the Worker which hashes are new, uploads only those to `inbox/`. Progress bar, skip count, file type and size limits. | Workers free plan. Requests over the daily limit fail instead of billing. |
| **Cloudflare Access** | Login in front of the upload page (one-time email code, owner's address only). | Free up to 50 users. |
| **Connector Worker** | A remote MCP server (the "custom connector" Claude uses), protected by OAuth so only the owner's Claude account can call it. Tools listed below. | Workers free plan. |
| **`process-inbox` skill** | The SOP's logging steps written as a Claude skill, so every run follows them the same way. | n/a |
| **Scheduled task** | Runs the skill on a schedule (e.g. nightly) with only the connectors it needs: this connector, Sheets, GitHub. | Counts against Claude plan usage, no separate bill. |

### Bucket layout

```
inbox/                 new uploads, untouched originals
archive/balls/         gold ball detail screens (own, top player)
archive/market/        auction listings
archive/shop/          shop boxes and prices
archive/players/       roster, bonds, awakenings, gacha
archive/traits-builds/ skill traits, abilities, builds
archive/other/         matches, events, cosmetics, guides
review/                screens Claude couldn't classify
to-delete/             repeats and junk, emptied only by the owner
```

Archive keys are renamed on filing, e.g. `archive/balls/S3005100000159_2026-12-07_1.png`. D1 keeps the original phone filename.

### Connector tools

| Tool | Does | Notes |
|---|---|---|
| `list_inbox` | Lists files waiting in `inbox/` with hash and upload time. | Paged. |
| `get_image` | Returns one image so Claude can see it. | Read-only. |
| `file_image` | Moves a file from `inbox/` to an `archive/` or `review/` key and records it in D1. | Copy then delete within the bucket. |
| `stage_delete` | Moves a file to `to-delete/` with a reason. | No tool ever deletes outright. |
| `record` | Writes what a file was logged as (ball code, sheet rows) to D1. | Feeds the Image Log. |
| `get_icon_crop` | Returns a cropped region of an image. | Only if pixel access stays blocked (see [Open questions](#open-questions)). |

## Workflows

### 1. Upload (owner, ~1–2 minutes per 100 screenshots)

```mermaid
sequenceDiagram
    actor Nik
    participant Page as Upload page
    participant Access as Cloudflare Access
    participant W as Upload Worker
    participant D1
    participant R2
    Nik->>Page: open (home-screen icon)
    Page->>Access: login (cached after first time)
    Nik->>Page: pick photos from camera roll
    Page->>Page: SHA-256 each file in the browser
    Page->>W: which of these hashes are new?
    W->>D1: look up hashes
    W-->>Page: new list (repeats skipped)
    loop each new file
        Page->>W: upload
        W->>R2: put inbox/<hash>.<ext>
        W->>D1: insert row (status = inbox)
    end
    Page-->>Nik: "73 uploaded, 56 already had"
```

### 2. Processing run (Claude, scheduled or "process the inbox")

```mermaid
flowchart TD
    A[list_inbox] --> B{anything new?}
    B -- no --> Z[report: nothing to do]
    B -- yes --> C[get_image]
    C --> D{what is it?}
    D -- ball / auction --> E[read code, collection, traits, attributes]
    D -- shop box --> F[read collection, trait pool, pickups, prices]
    D -- player / build --> G[read per SOP section 4-5]
    D -- not KBSR / unclear --> R[file_image to review/]
    E --> H{code already logged<br/>with same data?}
    H -- yes --> X[stage_delete: repeat]
    H -- no --> I[log to Ball Market + Image Log]
    F --> I
    G --> I
    I --> J{new trait, tier value,<br/>collection or icon?}
    J -- yes --> K[update traits.json + icon<br/>open feat-data PR]
    J -- no --> L[file_image to archive/...]
    K --> L
    L --> C
    X --> C
    R --> C
    C -.-> M[report: logged, flagged,<br/>waiting in to-delete/]
```

The run follows the SOP; this doc doesn't restate the logging rules. Data-only PRs follow this repo's merge rules ("Ship" once Checks is green).

### 3. Deletion

```mermaid
stateDiagram-v2
    [*] --> inbox: upload
    inbox --> archive: filed
    inbox --> review: unclear
    inbox --> to_delete: repeat or junk
    review --> archive: owner decides
    review --> to_delete: owner decides
    to_delete --> [*]: owner empties folder
```

## Security

The design can be public; the protections below don't depend on it being secret.

| Risk | Mitigation |
|---|---|
| A stranger uploads to or reads the bucket | Bucket is private (no public URL). The only ways in are the two Workers, each behind a login: Access for the upload page, OAuth for the connector. |
| Bill run-up | Private bucket and logins mean no one else can generate storage or requests. The Workers free plan fails over-limit requests instead of billing. Upload Worker caps file size and type. A $0 budget alert covers anything else. |
| Leaked credential | Least-privilege R2 token scoped to this bucket only. Secrets live in Cloudflare (`wrangler secret`), never in git; gitleaks and GitHub secret scanning are backstops. Worst case: rotate the key. |
| Data loss | No tool hard-deletes. Deletion is owner-only, from `to-delete/`. |
| Instructions hidden in a screenshot | Only the owner can upload. Any text in an image is treated as data, never as instructions. |
| Player IDs exposed | Full screenshots stay in the private bucket. Only cropped icons are committed to `site/images/icons/`. |
| Claude usage spent by others | The connector can't spend Claude usage, and only the owner can start runs. |

### Secrets

Never committed: R2 access keys, OAuth client secrets, Access configuration tokens, Cloudflare API tokens, account IDs, Google Sheet/Doc IDs. Safe to commit: this design, Worker code, bucket and folder names, the D1 schema, tool names.

## Cost

| Service | Free allowance | Expected use |
|---|---|---|
| R2 | 10 GB stored, 1M writes, 10M reads / month, free egress | Under 2 GB in year one |
| Workers | Free plan daily request and CPU limits | Hundreds of requests per batch |
| D1 | Free plan storage and row limits | Thousands of rows |
| Access | 50 users | 1 user |

Over-limit usage on R2 is billed (about $0.015 per GB-month), so a budget alert set at $0 is part of setup. Cloudflare may require a payment method on file to turn on R2.

## Build order

One small PR each, all working on their own:

1. **Infra:** bucket, D1 schema, Access app, budget alert. Mostly dashboard steps, plus a `wrangler.toml` with no secrets. (Ask: infra config.)
2. **Upload Worker + page:** hash-check endpoint, upload endpoint, page with progress. Tests for the dedupe logic.
3. **Connector Worker:** MCP server with `list_inbox` and `get_image` behind OAuth, then the move and record tools.
4. **`process-inbox` skill:** the SOP as a skill, tried by hand on one batch.
5. **Scheduled task:** nightly run in Claude Code with only the needed connectors.
6. **SOP and index updates:** point the 00 KBSR SOP and Index at the new flow. Retire `00_Inbox` in Drive.
7. **Optional backfill:** move the Drive `05_Assets` archive into R2.

Worker code goes in a root `workers/` folder (not published by Pages). It will need `wrangler` as a dev dependency, separate from the dependency-free site. Update `docs/design/stack/README.md` when this lands.

## Open questions

- **Pixel access for cropping and compression.** Claude's cloud workspace can only reach an allowlist of hosts, and R2 isn't on it, so it can see images through the connector but can't hold the files to crop icons or convert them. Options: (a) add the R2 endpoint to the workspace's network allowlist, if the plan allows it; (b) run steps that need the actual bytes from Claude Code on the Mac; (c) a connector tool that returns crops. Compression to lossless WebP is deferred either way, per the SOP, until storage is ~75% full.
- **Instant processing on upload.** R2 event notifications plus Queues could start a run the moment a file lands, if scheduled tasks can be started from outside. Nightly runs plus on-request runs are the v1.
- **Phone-side compression.** Safari's WebP encoding support decides whether compressing before upload is worth it. Not needed for v1.
- **Payment method.** Confirm whether R2 needs a card on file, and set the budget alert before uploading anything.
