# Building on Teable

**English** | [简体中文](README.zh-CN.md) | [Live Handbook Site](https://app1rqkgcqbt0pxvojm.teable.app)

Language-agnostic engineering patterns and real-world problem cases for building business apps, dashboards, integrations, and automations on **Teable** — written for both **developers** and **AI coding agents** (progressive disclosure: start here, open only the case you need).

## Four Core Truths

Whether you write TypeScript, JavaScript, Python, Go, Java, or RPA flows, most production issues happen when code treats a collaborative multidimensional table like a disposable scratchpad:

1. **Rows have durable identity (`recId`)** — links, comments, and manually edited columns depend on them; update in place instead of deleting and recreating.
2. **Every `DELETE` has storage cost** — deletions write snapshots to trash tables and amplify database WAL logs; unchanged data should produce 0 writes and 0 deletes.
3. **Wide tables punish over-fetching** — query only what is on screen (server-side paging, filtering, and `projection[]`), and never serialize independent reads behind artificial sleeps.
4. **Writes are not uniformly idempotent** — enforce `Create → Update → Delete`, guard against empty sources, and never blindly retry `POST` timeouts.

## Cases (Open Only What Matches Your Problem)

| Symptom / Scenario | Core Problem Abstracted | Case |
| --- | --- | --- |
| App takes 10–120s to load even though API calls take ~30 ms | Serial sleep queues, repeated auth reads, full wide-table & archive loads, full reload after save | [01 · Slow App Initial Load](cases/01-slow-app-initial-load.md) |
| Scheduled sync bloats trash/disk and wipes manual columns or `recId` | Periodic delete-all + re-insert, duplicate-key group rebuilds, single-row delete+insert | [02 · Trash & Disk Bloat on Sync](cases/02-trash-and-disk-bloat-on-sync.md) |
| Sync wipes live table on upstream failure, or creates duplicate rows | Delete-before-create, empty-source wipe, retrying `POST` timeouts, unbounded delete loops | [03 · Data Loss & Duplicate Writes](cases/03-sync-data-loss-and-duplicates.md) |
| Sync breaks with `404`/`400` after column edits, or rewrites unchanged rows | Schema drift, writing computed cols, `""`/`NaN` dirty values, timezone/format mismatch | [04 · Schema Drift & Dirty Writes](cases/04-schema-drift-and-dirty-writes.md) |
| Deep pagination slows down, batch delete hits `414`, or Link/File writes fail | Missing `cursor`/`projection[]`, oversized `DELETE` URLs, wrong Link/Attachment payloads | [05 · Large-Table Queries, Batch Limits & Rich Fields](cases/05-large-table-query-and-writes.md) |

## For AI Coding Agents

Point your agent to [`AGENTS.md`](AGENTS.md) — it provides compact guardrails and routes the agent to the exact case file only when relevant.

## License

[MIT](LICENSE)
