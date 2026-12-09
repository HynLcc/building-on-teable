# Case 01: Slow App Initial Load (10–120s While APIs Take ~30 ms)

**English** | [简体中文](zh-CN/01-slow-app-initial-load.md)

## 1. The Problem

An internal web app, ERP module, or dashboard built on Teable takes **10–120 seconds** to load its first screen, and feels sluggish after every edit — even though the underlying tables only hold hundreds to tens of thousands of rows and Teable's own API median latency is **25–50 ms**.

## 2. Why It Happens

The bottleneck is almost never the database; it is how the client (often AI-generated code) orchestrates reads:

1. **Artificial serial throttling**: every read is pushed through a single global queue with a hardcoded delay (e.g., `100ms+` sleep before each call) "to avoid rate limits." Eighty fast queries turn into 25+ seconds of idle waiting.
2. **Repeated auth and config lookups**: the app re-queries user profile, role permissions, settings, or stage definitions before every business table read (sometimes 5–6 redundant queries per table).
3. **Over-fetching wide & archive tables**: initial load fetches entire 50–120 column tables — plus archive tables, attachments, settings panels, and modals — just to filter and slice 20 rows in client memory.
4. **Full-sheet reload after every save**: editing 1 record triggers a full re-read of every table powering the dashboard.

## 3. How to Solve It

1. **Read only what is on screen**
   Push pagination (`take=20–100`) and filtering (`filter` or `viewId`) to the server. Never download a full table or archive table to filter in memory.
2. **Fetch only visible columns with `projection[]`**
   On wide tables, list only the columns rendered on screen; load detail records, attachments, archive tabs, settings, and dialogs **on demand** when opened:
   ```http
   GET /api/table/{tableId}/record?take=20&projection[]=OrderNo&projection[]=Status&projection[]=Amount&filter={"conjunction":"and","filterSet":[{"fieldId":"fldStatus","operator":"is","value":"Open"}]}
   ```
3. **Load shared context once and cache it**
   Fetch signed-in user, roles, settings, and stage definitions once per session/page load and reuse them across all views and components.
4. **Run independent reads with bounded concurrency (~6)**
   Remove hardcoded client-side sleeps. Fire independent reads concurrently up to ~6 in flight, and back off/retry **only** when the server actually returns HTTP `429`.
5. **Refresh only the changed row after saving**
   After `PATCH /api/table/{tableId}/record/{recordId}`, merge the returned record directly into local UI state instead of reloading the whole table.

### How to Verify
- Network waterfall shows **< 10 requests** on initial load (no repeated auth/config calls, no archive reads).
- Payload contains only visible columns and first-page rows; initial load drops to **1–2 seconds**.
- Saving a row triggers 1 `PATCH` and 0 full-table `GET` reloads.
