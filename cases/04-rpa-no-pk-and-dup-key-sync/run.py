# -*- coding: utf-8 -*-
"""
Case 04: Eliminating trash bloat in scheduled RPA syncs:
  Part A: 20 scheduled runs on a no-primary-key table (Violent Delete+Insert vs _row_hash Multiset Diff-Sync).
  Part B: Duplicate unique_fields group reconciliation (Minimal-Diff In-Place PATCH, 0 deletes).
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from lib.mock_server import MockTeableServer, MockTeableState
from lib.sync_engine import sync_by_unique_key, sync_without_primary_key
from lib.teable_client import TeableClient


def _make_snapshot_rows(tick):
    """80 rows including 2 legitimate duplicate rows; only 1 row changes on tick 10."""
    rows = []
    for i in range(78):
        val = 100 + i + (1 if (i == 0 and tick >= 10) else 0)
        rows.append({"Line": "Line-%02d" % (i % 10), "Sensor": "S-%03d" % i, "Reading": val})
    # Two identical legitimate rows (multiset must keep BOTH!)
    rows.append({"Line": "Line-00", "Sensor": "DUP-SENSOR", "Reading": 50})
    rows.append({"Line": "Line-00", "Sensor": "DUP-SENSOR", "Reading": 50})
    return rows


def run_demo():
    fields_no_pk = [
        {"id": "fldLine", "name": "Line", "type": "singleLineText", "isComputed": False},
        {"id": "fldSensor", "name": "Sensor", "type": "singleLineText", "isComputed": False},
        {"id": "fldReading", "name": "Reading", "type": "number", "isComputed": False},
        {"id": "fldHash", "name": "_row_hash", "type": "singleLineText", "isComputed": False},
    ]

    # ------------------------------------------------------------------
    # Part A-1: Anti-Pattern (Delete-All + Re-Insert x 20 ticks)
    # ------------------------------------------------------------------
    bad_state = MockTeableState()
    bad_state.create_table("tblViolent", fields_no_pk, [])
    with MockTeableServer(bad_state) as srv:
        c = TeableClient(srv.base_url, "demo-token", sleep_fn=lambda _: None)
        for tick in range(20):
            existing = c.list_records("tblViolent", page_size=200)
            if existing:
                c.delete_records("tblViolent", [r["id"] for r in existing], batch_size=100)
            c.create_records("tblViolent", _make_snapshot_rows(tick))
        bad_trash_batches = bad_state.metrics["table_trash_batches"]
        bad_trash_rows = bad_state.metrics["record_trash_rows"]
        bad_final_rows = len(bad_state.get_records_snapshot("tblViolent"))
        c.close()

    # ------------------------------------------------------------------
    # Part A-2: Best Practice (_row_hash Multiset Diff-Sync x 20 ticks)
    # ------------------------------------------------------------------
    good_state = MockTeableState()
    good_state.create_table("tblDiffSync", fields_no_pk, [])
    with MockTeableServer(good_state) as srv:
        c = TeableClient(srv.base_url, "demo-token", sleep_fn=lambda _: None)
        for tick in range(20):
            sync_without_primary_key(c, "tblDiffSync", _make_snapshot_rows(tick))
        good_trash_batches = good_state.metrics["table_trash_batches"]
        good_trash_rows = good_state.metrics["record_trash_rows"]
        good_final_rows = len(good_state.get_records_snapshot("tblDiffSync"))
        c.close()

    # ------------------------------------------------------------------
    # Part B: Duplicate unique_fields -> Minimal-Diff In-Place PATCH
    # ------------------------------------------------------------------
    dup_state = MockTeableState()
    dup_fields = [
        {"id": "fldSite", "name": "Site", "type": "singleLineText", "isComputed": False},
        {"id": "fldItem", "name": "Item", "type": "singleLineText", "isComputed": False},
        {"id": "fldVal", "name": "Metric", "type": "number", "isComputed": False},
        {"id": "fldNote", "name": "ManualNote", "type": "singleLineText", "isComputed": False},
    ]
    # Three rows share the SAME unique_field ("Site": "Site-A")
    dup_state.create_table(
        "tblDupKey",
        dup_fields,
        [
            {"Site": "Site-A", "Item": "Pump-1", "Metric": 10, "ManualNote": "Checked"},
            {"Site": "Site-A", "Item": "Pump-2", "Metric": 20, "ManualNote": "Keep-Me"},
            {"Site": "Site-A", "Item": "Pump-3", "Metric": 30, "ManualNote": "OK"},
        ],
    )
    with MockTeableServer(dup_state) as srv:
        c = TeableClient(srv.base_url, "demo-token", sleep_fn=lambda _: None)
        before_ids = [r["id"] for r in dup_state.get_records_snapshot("tblDupKey")]
        # Only Pump-2 changes Metric 20 -> 25; Pump-1 & Pump-3 unchanged!
        dup_res = sync_by_unique_key(
            c,
            "tblDupKey",
            [
                {"Site": "Site-A", "Item": "Pump-1", "Metric": 10},
                {"Site": "Site-A", "Item": "Pump-2", "Metric": 25},
                {"Site": "Site-A", "Item": "Pump-3", "Metric": 30},
            ],
            unique_fields=["Site"],
        )
        after_snap = dup_state.get_records_snapshot("tblDupKey")
        after_ids = [r["id"] for r in after_snap]
        pump2_note = [r["fields"].get("ManualNote") for r in after_snap if r["fields"].get("Item") == "Pump-2"][0]
        dup_trash_rows = dup_state.metrics["record_trash_rows"]
        c.close()

    return {
        "part_a_violent": {"trash_batches": bad_trash_batches, "trash_rows": bad_trash_rows, "final_rows": bad_final_rows},
        "part_a_diff": {"trash_batches": good_trash_batches, "trash_rows": good_trash_rows, "final_rows": good_final_rows},
        "part_b_dup_group": {
            "summary": dup_res,
            "rec_ids_preserved": before_ids == after_ids,
            "manual_note_preserved": pump2_note,
            "trash_rows": dup_trash_rows,
        },
    }


if __name__ == "__main__":
    res = run_demo()
    v, d = res["part_a_violent"], res["part_a_diff"]
    b = res["part_b_dup_group"]
    print("=== Case 04-A: 20 Scheduled RPA Runs (80 rows incl. duplicates) ===")
    print("  [Violent Delete+Insert] table_trash_batches=%2d | record_trash_rows=%4d | rows=%d" % (
        v["trash_batches"], v["trash_rows"], v["final_rows"]
    ))
    print("  [_row_hash Diff-Sync  ] table_trash_batches=%2d | record_trash_rows=%4d | rows=%d" % (
        d["trash_batches"], d["trash_rows"], d["final_rows"]
    ))
    print("=== Case 04-B: Duplicate unique_fields Group Minimal-Diff PATCH ===")
    print("  Result: created=%d updated=%d deleted=%d unchanged=%d | trash_rows=%d | recIds_kept=%s | note=%s" % (
        b["summary"]["created"], b["summary"]["updated"], b["summary"]["deleted"], b["summary"]["unchanged"],
        b["trash_rows"], b["rec_ids_preserved"], b["manual_note_preserved"],
    ))
