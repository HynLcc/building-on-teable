# Case 04: Schema Drift, Dirty Values & False-Positive Diffs

**English** | [简体中文](zh-CN/04-schema-drift-and-dirty-writes.md)

## 1. The Problem

- A collaborator renames/removes a column or adds a formula/rollup column, and the sync job immediately fails with `404 Field not found` or `400`.
- Blank cells (`""`), `"NaN"`, or `Infinity` from Excel/CSV/SQL exports trigger type validation errors or pollute numeric/date columns.
- Even when nothing changed, a diff-sync keeps updating or deleting/re-inserting every row on every run.

## 2. Why It Happens

1. **Blind writes & unvalidated `projection[]`**: Teable rejects unknown fields in both write payloads and `GET ...?projection[]=` with `404`, and rejects writes to computed fields (`isComputed: true` — formula, lookup, rollup, auto-number, created/modified time).
2. **Raw dirty values**: empty strings `""`, whitespace-only strings, `NaN`, and `Inf` are not equivalent to `null` for numeric, date, or select fields.
3. **Unnormalized diff comparisons**:
   - Teable returns dates as UTC ISO strings (e.g., `2026-06-01T16:00:00.000Z`), whereas local sources provide `2026-06-02` or `2026-06-02 00:00:00` (UTC+8). Without UTC-ms alignment, date columns (especially inside `unique_fields`) mismatch on every run!
   - Teable returns Link/User cells as objects (`{"id": "...", "title": "Alice"}`), whereas local data has `"Alice"`.
   - Minor formatting differences (`"42.0"` vs `42`, `\r\n` vs `\n`, trailing spaces) trigger unnecessary `PATCH` writes.

## 3. How to Solve It

1. **Preflight schema metadata (with `403` fallback)**
   Before syncing, call:
   ```http
   GET /api/table/{tableId}/field
   ```
   - Drop any source column that does not exist or has `isComputed === true` (log the dropped column names).
   - Build `projection[]` strictly from verified existing field names.
   - If the token lacks field-read permission (`403`), degrade gracefully (skip `projection[]` and proceed rather than aborting).
2. **Sanitize values before writing**
   Convert `""`, whitespace-only strings, `"NaN"`, `NaN`, and `Infinity` to `null` before `POST`/`PATCH`.
3. **Normalize values before diffing (never mutate the raw display unnecessarily)**
   Normalize both local and remote values into a canonical form for comparison:
   - Parse date/datetime strings into UTC epoch milliseconds (applying the table's local timezone when offset is omitted).
   - Normalize numeric strings (`"42.0"` → `"42"`), trim outer whitespace, convert `\r\n` → `\n`.
   - Extract `title` / `name` from Link and User objects.

### How to Verify
- Adding an unknown column or formula column to the input logs it as dropped and completes with `200`/`201`.
- Re-syncing identical rows with mixed date formats (`2026-06-02` vs `2026-06-01T16:00:00.000Z`) produces **0 updates and 0 deletes**.
