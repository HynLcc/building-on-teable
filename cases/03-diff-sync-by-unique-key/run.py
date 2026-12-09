# -*- coding: utf-8 -*-
"""
Case 03: Diff-sync by unique business key(s) with normalization, empty-source guard,
and Create -> Update -> Delete failure protection.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from lib.mock_server import MockTeableServer, MockTeableState
from lib.sync_engine import sync_by_unique_key
from lib.teable_client import TeableClient


def run_demo():
    state = MockTeableState()
    fields = [
        {"id": "fldCode", "name": "DeviceCode", "type": "singleLineText", "isComputed": False},
        {"id": "fldDate", "name": "InspectDate", "type": "date", "isComputed": False},
        {"id": "fldTemp", "name": "TempC", "type": "number", "isComputed": False},
        {"id": "fldOwner", "name": "Owner", "type": "user", "isComputed": False},
        {"id": "fldManualNote", "name": "ManualNote", "type": "longText", "isComputed": False},
    ]
    # Existing remote records: note UTC ISO date, User object, and a manual column NOT in sync source!
    initial = [
        {
            "DeviceCode": "DEV-01",
            "InspectDate": "2026-06-01T16:00:00.000Z",  # == 2026-06-02 in UTC+8
            "TempC": 42,
            "Owner": {"id": "usr001", "title": "Alice"},
            "ManualNote": "Keep this human comment!",
        },
        {
            "DeviceCode": "DEV-02",
            "InspectDate": "2026-06-01T16:00:00.000Z",
            "TempC": 55,
            "Owner": {"id": "usr002", "title": "Bob"},
            "ManualNote": "Important approval note",
        },
        {
            "DeviceCode": "DEV-03",
            "InspectDate": "2026-06-01T16:00:00.000Z",
            "TempC": 30,
            "Owner": {"id": "usr003", "title": "Carol"},
            "ManualNote": "Retired device",
        },
    ]
    state.create_table("tblInspect", fields, initial)

    with MockTeableServer(state) as srv:
        client = TeableClient(srv.base_url, "demo-token", sleep_fn=lambda _: None)

        # Round 1: DEV-01 unchanged (different date format & string float), DEV-02 changed,
        #          DEV-03 removed, DEV-04 added
        source_r1 = [
            {"DeviceCode": "DEV-01", "InspectDate": "2026-06-02", "TempC": "42.0", "Owner": "Alice"},
            {"DeviceCode": "DEV-02", "InspectDate": "2026-06-02", "TempC": 68, "Owner": "Bob"},
            {"DeviceCode": "DEV-04", "InspectDate": "2026-06-02", "TempC": 37, "Owner": "Dave"},
        ]
        r1 = sync_by_unique_key(client, "tblInspect", source_r1, unique_fields=["DeviceCode", "InspectDate"])

        # Verify DEV-02 kept its ManualNote after in-place PATCH!
        snap_after_r1 = state.get_records_snapshot("tblInspect")
        dev02_note = [r["fields"].get("ManualNote") for r in snap_after_r1 if r["fields"].get("DeviceCode") == "DEV-02"][0]

        # Round 2: Upstream outage returns empty list -> MUST NOT wipe the table!
        r2_empty = sync_by_unique_key(client, "tblInspect", [], unique_fields=["DeviceCode", "InspectDate"])

        # Round 3: Inject a POST failure -> DELETE MUST BE SKIPPED!
        state.inject_fault("POST", ("status", 400, "Simulated validation error"))
        r3_write_fail = sync_by_unique_key(
            client,
            "tblInspect",
            [{"DeviceCode": "DEV-99", "InspectDate": "2026-06-02", "TempC": 50, "Owner": "Eve"}],
            unique_fields=["DeviceCode", "InspectDate"],
        )
        final_count = len(state.get_records_snapshot("tblInspect"))
        client.close()

    return {
        "round1": r1,
        "dev02_manual_note_preserved": dev02_note,
        "round2_empty_guard": r2_empty,
        "round3_delete_blocked": r3_write_fail,
        "final_row_count": final_count,
    }


if __name__ == "__main__":
    res = run_demo()
    print("=== Case 03: Unique-Key Diff-Sync ===")
    print("  Round 1 (diff sync)       :", res["round1"])
    print("  ManualNote preserved?     :", res["dev02_manual_note_preserved"])
    print("  Round 2 (empty source)    :", res["round2_empty_guard"])
    print("  Round 3 (write fail guard):", res["round3_delete_blocked"])
    print("  Final table rows          :", res["final_row_count"])
