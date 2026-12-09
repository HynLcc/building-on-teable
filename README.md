# Teable API Cookbook

**English** | [简体中文](README.zh-CN.md)

> Language-agnostic Teable REST API best practices and runnable mini-cases for **enterprise developers, RPA engineers, and AI coding agents**.  
> Ships with a zero-dependency local mock Teable server — **no token needed to run and compare anti-patterns vs. best practices offline**.

---

## Core Mental Model (Language-Agnostic)

Whether you build with **TypeScript / JavaScript, Python, Go, Java, RPA tools, or AI coding agents**, the exact same production bugs happen whenever code treats a **collaborative multidimensional table** like a disposable scratchpad:

1. **Every row has a durable identity (`recId`)**: linked records, comments, and manually edited business columns rely on it. Never destroy and recreate rows on a schedule — reconcile diffs and `PATCH` in place.
2. **Every `DELETE` is heavy**: deletions write snapshots to `table_trash` / `record_trash` and amplify database WAL logs. Steady-state syncs with unchanged data must produce **0 creates, 0 updates, 0 deletes**.
3. **Wide collaborative tables are expensive to over-fetch**: tables often hold 50–120+ columns (formulas, lookups, long text, attachments). Always push pagination & filtering to the server, request only visible fields via `projection[]`, cache shared auth/config, and use bounded concurrency (~6) instead of serial `sleep()` queues.
4. **Writes are not all idempotent**: never auto-retry `POST` timeouts, always run `Create → Update → Delete` with a write-failure guard, and never wipe live tables when an upstream source returns 0 rows.

The runnable demos in `cases/` happen to be written in zero-dependency Python so anyone can run them in one command, but **every rule and API pattern applies identically across JS/TS, Python, Go, Java, and RPA**.

---

## Scenario Matrix (9 Runnable Cases)

| Scenario | Common Pitfall | Best Practice | Case |
| --- | --- | --- | --- |
| **Web App / Internal ERP / Dashboard Load** | AI-generated code turns ~30 ms APIs into 10–120s screen loads | Bounded concurrency (~6) + cache shared auth/config + server-side filter/pagination + `projection[]` + lazy panels + single-row update after save | [01-app-fast-loading](cases/01-app-fast-loading/) |
| **Large-Table Reads & Filtered Exports** | Fetching all columns on every page or slow deep `skip` | `take <= 1000` + `cursor` pagination + validated `projection[]` + server `filter` / `viewId` | [02-read-pagination-and-projection](cases/02-read-pagination-and-projection/) |
| **Diff-Sync with Unique Business Keys** | Full delete+insert breaks `recId`; timezone mismatch causes false diffs | **`Create → Update → Delete`**; UTC/local date, whitespace & Link/User normalization + empty-source guard | [03-diff-sync-by-unique-key](cases/03-diff-sync-by-unique-key/) |
| **No-PK Tables & Duplicate-Key RPA Sync** | Full table wipes or duplicate-key group rebuilds explode trash & disk | Multiset `_row_hash` (`#1/#2`) diff-sync for no-PK tables; **minimal-diff in-place `PATCH`** for duplicate keys | [04-rpa-no-pk-and-dup-key-sync](cases/04-rpa-no-pk-and-dup-key-sync/) |
| **Single-Row KPI / Status Cards** | Deleting & recreating 1 row on every schedule tick | Always in-place `PATCH` on the existing row (0 deletes, 0 trash) | [05-single-row-summary-update](cases/05-single-row-summary-update/) |
| **Bulk Historical Cleanup** | >200 IDs in one `DELETE` triggers HTTP 414; broken retry loops | **100 IDs/batch** + bounded iteration + **3-consecutive-batch circuit breaker** | [06-safe-batch-delete-and-breaker](cases/06-safe-batch-delete-and-breaker/) |
| **Evolving Schemas, Formulas & Dirty Excel Data** | Column changes break sync with 404; writing computed cols / `NaN` / `""` fails | Preflight `GET /field` to strip unknown & `isComputed` cols (403 fallback) + sanitize `""`/`NaN` to `null` | [07-metadata-preflight-and-sanitize](cases/07-metadata-preflight-and-sanitize/) |
| **Unstable Networks / `429` / `503` Spikes** | Retrying `POST` timeouts duplicates rows; retrying `400` wastes quota | Reuse HTTP connection pools + retry only `429`/`5xx` & idempotent timeouts (**never retry `4xx` or `POST` timeouts**) | [08-http-session-and-smart-retry](cases/08-http-session-and-smart-retry/) |
| **Link Fields & Local Attachment Uploads** | Unsure how to write Link cells or upload local files | Write Link by target `recId` (`{"id": "rec..."}`); upload files via `uploadAttachment` | [09-link-and-attachment-write](cases/09-link-and-attachment-write/) |

---

## 1-Minute Offline Quickstart (No Token Required)

```bash
git clone https://github.com/HynLcc/teable-api-cookbook.git
cd teable-api-cookbook

# Case 01: Compare AI Slow-App pattern vs. Fast-App best practice
python3 cases/01-app-fast-loading/run.py

# Case 04: Compare 20 ticks of Violent Delete+Insert vs. Diff-Sync (trash rows: 1520 -> 1)
python3 cases/04-rpa-no-pk-and-dup-key-sync/run.py

# Run all 9 cases end-to-end against the built-in mock server
python3 -m unittest discover -s tests -v
```

To try read-only `--live` mode against a real Teable table:

```bash
export TEABLE_BASE_URL="https://app.teable.ai"
export TEABLE_TOKEN="teable_pat_xxx"
export TEABLE_TABLE_ID="tblXXXXXXXXXXXXXX"
python3 cases/02-read-pagination-and-projection/run.py --live
```

---

## Docs & Reference Library

- [`AGENTS.md`](AGENTS.md) — Concise rules for AI coding agents generating Teable apps or sync scripts.
- [`docs/SOP.md`](docs/SOP.md) ([简体中文](docs/SOP.zh-CN.md)) — Customer-ready API & RPA integration SOP.
- [`lib/`](lib/) — Reusable reference client (`teable_client.py`), diff-sync engine (`sync_engine.py`), and local mock server (`mock_server.py`).

## License

[MIT](LICENSE)
