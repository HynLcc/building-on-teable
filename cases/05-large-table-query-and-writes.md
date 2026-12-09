# Case 05: Large-Table Queries, Batch Limits & Rich Fields (Link / Attachment)

**English** | [简体中文](zh-CN/05-large-table-query-and-writes.md)

## 1. The Problem

- Reading a table with tens of thousands of rows slows down progressively on later pages or returns `400` / `404`.
- Bulk deletes fail with **HTTP `414 URI Too Long`**.
- Writing Link fields or uploading local files to Attachment fields fails due to payload mismatch.

## 2. Why It Happens

1. **Exceeding endpoint limits**: `GET /record` enforces `take <= 1000`; deep `skip` offsets scan more rows on each page; `DELETE /record` passes `recordIds[]` in the query string, so sending >200 IDs overflows URL length limits and spikes backend memory.
2. **Unintentional view filtering**: passing `viewId` inherits that view's filters — if a collaborator later changes the view filter, sync jobs silently miss existing rows and insert duplicates.
3. **Incorrect rich-field shapes**: writing raw file paths to an attachment column or ambiguous display strings to a Link column fails or binds the wrong record.

## 3. How to Solve It

### Safe Endpoint Limits Reference

| Operation | Endpoint | Recommended Batch / Limit |
| --- | --- | --- |
| List fields | `GET /api/table/{tableId}/field` | Full table |
| List records | `GET /api/table/{tableId}/record` | `take <= 1000` (UI: `20–100`, Sync: `200–500`), paginate with `nextCursor` |
| Batch create | `POST /api/table/{tableId}/record` | `100–200` records/batch |
| Batch update | `PATCH /api/table/{tableId}/record` | `100–200` records/batch |
| Single update | `PATCH /api/table/{tableId}/record/{recordId}` | `1` record |
| Batch delete | `DELETE /api/table/{tableId}/record?recordIds[]=...` | **`100` IDs/batch** (hard max `200`) |
| Upload attachment | `POST /api/table/{tableId}/record/{recordId}/{fieldId}/uploadAttachment` | `1` file (`multipart/form-data`, field name `file`) |

### Key Patterns

1. **Cursor pagination + `projection[]` + explicit `viewId` contract**
   - Pass the previous response's `nextCursor` as `cursor=...` instead of growing `skip`.
   - Always pass verified `projection[]` fields to avoid pulling unneeded long-text/attachment payloads.
   - Omit `viewId` (or pass `ignoreViewQuery=true`) when you need whole-table truth; if you intentionally scope to a `viewId`, lock/document that its filter must not be altered casually.
2. **Writing Link fields**
   Resolve the target record's `recId` first, then write `{"id": "recXXXX"}` (single link) or `[{"id": "rec1"}, {"id": "rec2"}]` (multi-link). Avoid relying solely on display text when duplicate titles can exist.
3. **Uploading local attachments**
   Create or locate the record to obtain `recordId`, then upload directly to the attachment field ID (`fld...`):
   ```http
   POST /api/table/{tableId}/record/{recordId}/{fieldId}/uploadAttachment
   Content-Type: multipart/form-data

   file=@report.pdf
   ```

### How to Verify
- Pagination iterates via `nextCursor` until no `nextCursor` is returned (no duplicate/skipped rows).
- Batch deletes never exceed `100` IDs per request and never trigger `414`.
- Link cells bind by `recId`; attachment upload returns the updated record containing the new attachment metadata.
