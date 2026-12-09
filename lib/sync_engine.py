# -*- coding: utf-8 -*-
"""
Diff-sync engine for Teable external integrations and RPA pipelines (Python 3.7+).

Prevents the #1 production anti-pattern ("delete all rows and re-insert every
schedule tick"), which inflates table_trash / record_trash and PostgreSQL WAL
archives and breaks record IDs / manual business columns.
"""

import calendar
import datetime
import hashlib
import json
import math
import re

from lib.teable_client import sanitize_fields


_ISO_DT_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d+))?)?)?(Z|[+-]\d{2}:?\d{2})?$"
)


def parse_datetime_utc_ms(value, local_tz_offset_hours=8):
    """
    Parse ISO-8601 / local datetime / date-only strings into UTC epoch ms.
    Returns None if `value` does not look like a date/datetime string.
    """
    if not isinstance(value, str):
        return None
    s = value.strip()
    m = _ISO_DT_RE.match(s)
    if not m:
        return None
    year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
    hour = int(m.group(4) or 0)
    minute = int(m.group(5) or 0)
    second = int(m.group(6) or 0)
    frac = m.group(7) or ""
    ms = int((frac + "000")[:3]) if frac else 0
    tz_part = m.group(8)

    try:
        dt = datetime.datetime(year, month, day, hour, minute, second)
    except ValueError:
        return None

    if tz_part is None:
        offset_seconds = int(local_tz_offset_hours * 3600)
    elif tz_part == "Z":
        offset_seconds = 0
    else:
        sign = 1 if tz_part[0] == "+" else -1
        tz_clean = tz_part[1:].replace(":", "")
        offset_seconds = sign * (int(tz_clean[:2]) * 3600 + int(tz_clean[2:4]) * 60)

    utc_epoch_sec = calendar.timegm(dt.timetuple()) - offset_seconds
    return utc_epoch_sec * 1000 + ms


def normalize_cell_value(value, local_tz_offset_hours=8):
    """
    Normalize a cell value from either local source data or Teable JSON response
    for accurate equality comparison.
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return ""
        if float(value).is_integer():
            return str(int(value))
        return ("%f" % float(value)).rstrip("0").rstrip(".")
    if isinstance(value, dict):
        # Teable Link / User cell object -> extract title or name or id
        for key in ("title", "name", "email", "id"):
            if value.get(key) is not None:
                return normalize_cell_value(value[key], local_tz_offset_hours)
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    if isinstance(value, list):
        items = [normalize_cell_value(v, local_tz_offset_hours) for v in value]
        items = [x for x in items if x != ""]
        return ",".join(items)

    s = str(value).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not s or s.lower() in ("nan", "none", "null"):
        return ""

    # Numeric string equivalence ("100.0" == "100")
    try:
        if not s.startswith("0") or s in ("0", "0.0") or s.startswith("0."):
            num = float(s)
            if not (math.isnan(num) or math.isinf(num)):
                if num.is_integer():
                    return str(int(num))
                return ("%f" % num).rstrip("0").rstrip(".")
    except ValueError:
        pass

    # Date/datetime UTC-ms equivalence ("2026-06-02" == "2026-06-01T16:00:00.000Z" in UTC+8)
    ts_ms = parse_datetime_utc_ms(s, local_tz_offset_hours=local_tz_offset_hours)
    if ts_ms is not None:
        return "__ts__:%d" % ts_ms

    return s


def _row_diff_fields(local_row, remote_fields, compare_cols, local_tz_offset_hours=8):
    """Return dict of fields that actually changed between local_row and remote_fields."""
    changed = {}
    for col in compare_cols:
        lv = normalize_cell_value(local_row.get(col), local_tz_offset_hours)
        rv = normalize_cell_value(remote_fields.get(col), local_tz_offset_hours)
        if lv != rv:
            changed[col] = local_row.get(col)
    return changed


def _match_duplicate_group(local_rows, remote_records, compare_cols, local_tz_offset_hours=8):
    """
    Minimal-change reconciliation when multiple rows share the same unique key:
    1) 1-to-1 exact-match elimination -> unchanged (0 API calls)
    2) Greedy minimum-diff pairing -> in-place PATCH (preserves recId & extra cols)
       (Falls back to O(m+n) positional pairing when m * n > 2500)
    3) Surplus rows -> CREATE or DELETE only.
    """
    to_create = []
    to_update = []
    to_delete = []
    unchanged = 0

    def canonical_sig(fields_dict):
        return tuple(
            normalize_cell_value(fields_dict.get(c), local_tz_offset_hours) for c in compare_cols
        )

    # Step 1: exact-match elimination via signature buckets
    remote_buckets = {}
    for rec in remote_records:
        sig = canonical_sig(rec.get("fields", {}))
        remote_buckets.setdefault(sig, []).append(rec)

    unmatched_local = []
    for lrow in local_rows:
        sig = canonical_sig(lrow)
        bucket = remote_buckets.get(sig)
        if bucket:
            bucket.pop(0)
            unchanged += 1
        else:
            unmatched_local.append(lrow)

    unmatched_remote = []
    for bucket in remote_buckets.values():
        unmatched_remote.extend(bucket)

    # Step 2: pair remaining local & remote rows into in-place PATCH updates
    if unmatched_local and unmatched_remote:
        m, n = len(unmatched_local), len(unmatched_remote)
        if m * n <= 2500:
            used_l = set()
            used_r = set()
            pairs = []
            for li, lrow in enumerate(unmatched_local):
                for ri, rrec in enumerate(unmatched_remote):
                    diff = _row_diff_fields(
                        lrow, rrec.get("fields", {}), compare_cols, local_tz_offset_hours
                    )
                    pairs.append((len(diff), li, ri, diff))
            pairs.sort(key=lambda x: (x[0], x[1], x[2]))
            for _, li, ri, diff in pairs:
                if li in used_l or ri in used_r:
                    continue
                used_l.add(li)
                used_r.add(ri)
                if diff:
                    to_update.append({"id": unmatched_remote[ri]["id"], "fields": diff})
                else:
                    unchanged += 1
            rem_local = [unmatched_local[i] for i in range(m) if i not in used_l]
            rem_remote = [unmatched_remote[i] for i in range(n) if i not in used_r]
        else:
            k = min(m, n)
            for i in range(k):
                diff = _row_diff_fields(
                    unmatched_local[i],
                    unmatched_remote[i].get("fields", {}),
                    compare_cols,
                    local_tz_offset_hours,
                )
                if diff:
                    to_update.append({"id": unmatched_remote[i]["id"], "fields": diff})
                else:
                    unchanged += 1
            rem_local = unmatched_local[k:]
            rem_remote = unmatched_remote[k:]
    else:
        rem_local = unmatched_local
        rem_remote = unmatched_remote

    # Step 3: only genuine surplus goes to CREATE or DELETE
    to_create.extend(rem_local)
    to_delete.extend([r["id"] for r in rem_remote])

    return to_create, to_update, to_delete, unchanged


def _prepare_columns(client, table_id, source_rows, required_cols=None, preflight_fields=True):
    """
    Collect columns present in source_rows, optionally filter against live field
    metadata to drop non-existent & computed columns, and compute safe projection.
    """
    source_cols = []
    seen = set()
    for row in source_rows:
        for k in row.keys():
            if k not in seen:
                seen.add(k)
                source_cols.append(k)
    for k in (required_cols or []):
        if k not in seen:
            seen.add(k)
            source_cols.append(k)

    dropped_columns = []
    projection = None

    if preflight_fields:
        meta = client.fetch_field_meta_safe(table_id)
        if meta["ok"]:
            valid_write_cols = []
            for col in source_cols:
                if col in meta["writable_names"]:
                    valid_write_cols.append(col)
                else:
                    dropped_columns.append(col)
            # Projection only sends columns confirmed to exist on the table (avoids 404).
            proj = [c for c in source_cols if c in meta["all_names"]]
            projection = proj if proj else None
            filtered_rows = []
            for row in source_rows:
                filtered_rows.append({k: v for k, v in row.items() if k in valid_write_cols})
            return filtered_rows, valid_write_cols, projection, dropped_columns

    return [dict(r) for r in source_rows], source_cols, None, dropped_columns


def sync_by_unique_key(
    client,
    table_id,
    source_rows,
    unique_fields,
    view_id=None,
    allow_empty_source_delete=False,
    preflight_fields=True,
    typecast=True,
    local_tz_offset_hours=8,
):
    """
    Diff-sync records using one or more business key columns (`unique_fields`).

    Guarantees:
    - Empty source guard (`allow_empty_source_delete=False` by default).
    - Execution order: Create -> Update -> Delete.
    - Delete is skipped if Create or Update had ANY failed batch.
    - Duplicate keys are reconciled via minimal-diff in-place PATCH (no full delete+reinsert).
    """
    if not unique_fields:
        raise ValueError("unique_fields must be a non-empty list of column names")

    valid_source = [r for r in (source_rows or []) if isinstance(r, dict) and r]
    if not valid_source and not allow_empty_source_delete:
        return {
            "success": True,
            "warning": "empty_source_skipped",
            "created": 0,
            "updated": 0,
            "deleted": 0,
            "unchanged": 0,
            "dropped_columns": [],
            "delete_skipped_due_to_write_error": False,
        }

    filtered_rows, compare_cols, projection, dropped_columns = _prepare_columns(
        client,
        table_id,
        valid_source,
        required_cols=unique_fields,
        preflight_fields=preflight_fields,
    )

    remote_records = client.list_records(
        table_id,
        view_id=view_id,
        projection=projection,
    )

    def build_key(fields_dict):
        return tuple(
            normalize_cell_value(fields_dict.get(k), local_tz_offset_hours) for k in unique_fields
        )

    local_groups = {}
    for row in filtered_rows:
        local_groups.setdefault(build_key(row), []).append(row)

    remote_groups = {}
    for rec in remote_records:
        remote_groups.setdefault(build_key(rec.get("fields", {})), []).append(rec)

    to_create = []
    to_update = []
    to_delete = []
    unchanged = 0

    all_keys = list(local_groups.keys()) + [k for k in remote_groups.keys() if k not in local_groups]
    for key in all_keys:
        l_list = local_groups.get(key, [])
        r_list = remote_groups.get(key, [])
        if len(l_list) == 1 and len(r_list) == 1:
            diff = _row_diff_fields(
                l_list[0], r_list[0].get("fields", {}), compare_cols, local_tz_offset_hours
            )
            if diff:
                to_update.append({"id": r_list[0]["id"], "fields": diff})
            else:
                unchanged += 1
        elif not r_list:
            to_create.extend(l_list)
        elif not l_list:
            to_delete.extend([r["id"] for r in r_list])
        else:
            c, u, d, eq = _match_duplicate_group(
                l_list, r_list, compare_cols, local_tz_offset_hours=local_tz_offset_hours
            )
            to_create.extend(c)
            to_update.extend(u)
            to_delete.extend(d)
            unchanged += eq

    # Safe order: Create -> Update -> Delete (block Delete on ANY write failure)
    create_res = client.create_records(table_id, to_create, typecast=typecast) if to_create else {
        "created_ids": [], "failed_batches": [], "circuit_broken": False
    }
    update_res = client.update_records(table_id, to_update, typecast=typecast) if to_update else {
        "updated_ids": [], "failed_batches": [], "circuit_broken": False
    }

    has_write_error = bool(create_res["failed_batches"] or update_res["failed_batches"])
    delete_skipped = False
    if to_delete and not has_write_error:
        delete_res = client.delete_records(table_id, to_delete)
    else:
        delete_skipped = bool(to_delete and has_write_error)
        delete_res = {"deleted_ids": [], "failed_batches": [], "circuit_broken": False}

    success = not (
        create_res["failed_batches"] or update_res["failed_batches"] or delete_res["failed_batches"]
    )
    return {
        "success": success,
        "warning": None,
        "created": len(create_res["created_ids"]),
        "updated": len(update_res["updated_ids"]),
        "deleted": len(delete_res["deleted_ids"]),
        "unchanged": unchanged,
        "dropped_columns": dropped_columns,
        "delete_skipped_due_to_write_error": delete_skipped,
        "deleted_record_ids": delete_res["deleted_ids"],
    }


def compute_row_hash(row_dict, cols, local_tz_offset_hours=8):
    """Deterministic MD5 digest across normalized column values."""
    canonical = [normalize_cell_value(row_dict.get(c), local_tz_offset_hours) for c in cols]
    raw = "\x1f".join(canonical).encode("utf-8")
    return hashlib.md5(raw).hexdigest()


def sync_without_primary_key(
    client,
    table_id,
    source_rows,
    hash_column="_row_hash",
    view_id=None,
    allow_empty_source_delete=False,
    preflight_fields=True,
    typecast=True,
    local_tz_offset_hours=8,
):
    """
    Multiset content-hash diff-sync for tables without a stable business primary key.

    Supports legitimate duplicate rows by appending `#1`, `#2`, ... occurrence indices
    to identical content hashes so every duplicate instance is tracked accurately.
    Unchanged rows trigger 0 creates and 0 deletes.
    """
    valid_source = [r for r in (source_rows or []) if isinstance(r, dict) and r]
    if not valid_source and not allow_empty_source_delete:
        return {
            "success": True,
            "warning": "empty_source_skipped",
            "created": 0,
            "deleted": 0,
            "unchanged": 0,
            "used_hash_column": False,
            "dropped_columns": [],
        }

    filtered_rows, compare_cols, projection, dropped_columns = _prepare_columns(
        client, table_id, valid_source, preflight_fields=preflight_fields
    )
    compare_cols = [c for c in compare_cols if c != hash_column]

    # Check if hash_column exists on the remote table
    meta = client.fetch_field_meta_safe(table_id) if preflight_fields else {"ok": False, "writable_names": set()}
    use_hash_col = bool(meta["ok"] and hash_column in meta["writable_names"])
    if use_hash_col and projection is not None and hash_column not in projection:
        projection = list(projection) + [hash_column]

    remote_records = client.list_records(table_id, view_id=view_id, projection=projection)

    def tag_multiset(rows_with_fields):
        counts = {}
        tagged = {}
        for item, fields_dict in rows_with_fields:
            base_h = (
                fields_dict.get(hash_column)
                if (use_hash_col and fields_dict.get(hash_column))
                else compute_row_hash(fields_dict, compare_cols, local_tz_offset_hours)
            )
            # Strip existing #n suffix if reading stored tagged hash
            if isinstance(base_h, str) and "#" in base_h:
                tagged_key = base_h
            else:
                idx = counts.get(base_h, 0) + 1
                counts[base_h] = idx
                tagged_key = "%s#%d" % (base_h, idx)
            tagged[tagged_key] = item
        return tagged

    local_tagged = {}
    local_counts = {}
    for row in filtered_rows:
        base_h = compute_row_hash(row, compare_cols, local_tz_offset_hours)
        idx = local_counts.get(base_h, 0) + 1
        local_counts[base_h] = idx
        key = "%s#%d" % (base_h, idx)
        row_copy = dict(row)
        if use_hash_col:
            row_copy[hash_column] = key
        local_tagged[key] = row_copy

    remote_tagged = tag_multiset([(r, r.get("fields", {})) for r in remote_records])

    to_create = [row for k, row in local_tagged.items() if k not in remote_tagged]
    to_delete = [rec["id"] for k, rec in remote_tagged.items() if k not in local_tagged]
    unchanged = len(local_tagged) - len(to_create)

    create_res = client.create_records(table_id, to_create, typecast=typecast) if to_create else {
        "created_ids": [], "failed_batches": [], "circuit_broken": False
    }
    delete_skipped = False
    if to_delete and not create_res["failed_batches"]:
        delete_res = client.delete_records(table_id, to_delete)
    else:
        delete_skipped = bool(to_delete and create_res["failed_batches"])
        delete_res = {"deleted_ids": [], "failed_batches": [], "circuit_broken": False}

    return {
        "success": not (create_res["failed_batches"] or delete_res["failed_batches"]),
        "warning": None,
        "created": len(create_res["created_ids"]),
        "deleted": len(delete_res["deleted_ids"]),
        "unchanged": unchanged,
        "used_hash_column": use_hash_col,
        "dropped_columns": dropped_columns,
        "delete_skipped_due_to_write_error": delete_skipped,
    }


def sync_single_row(client, table_id, summary_fields, view_id=None, typecast=True, local_tz_offset_hours=8):
    """
    In-place update for single-row KPI / dashboard status tables.
    - If table is empty -> POST 1 row.
    - If 1+ rows exist -> PATCH the first row only when values actually changed (0 deletes!).
    """
    filtered_rows, compare_cols, projection, dropped_columns = _prepare_columns(
        client, table_id, [summary_fields], preflight_fields=True
    )
    payload = sanitize_fields(filtered_rows[0])
    existing = client.list_records(table_id, view_id=view_id, projection=projection, page_size=5, max_pages=1)
    if not existing:
        res = client.create_records(table_id, [payload], typecast=typecast)
        return {
            "action": "created",
            "record_id": res["created_ids"][0] if res["created_ids"] else None,
            "dropped_columns": dropped_columns,
        }

    first = existing[0]
    diff = _row_diff_fields(payload, first.get("fields", {}), compare_cols, local_tz_offset_hours)
    if not diff:
        return {
            "action": "unchanged",
            "record_id": first["id"],
            "dropped_columns": dropped_columns,
        }

    client.update_record(table_id, first["id"], diff, typecast=typecast)
    return {
        "action": "updated",
        "record_id": first["id"],
        "updated_fields": sorted(diff.keys()),
        "dropped_columns": dropped_columns,
    }
