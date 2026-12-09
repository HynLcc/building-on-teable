# -*- coding: utf-8 -*-
"""
Case 05: Single-row KPI / status summary table in-place PATCH (0 deletes, 0 trash).
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from lib.mock_server import MockTeableServer, MockTeableState
from lib.sync_engine import sync_single_row
from lib.teable_client import TeableClient


def run_demo():
    state = MockTeableState()
    state.create_table(
        "tblSummary",
        [
            {"id": "fldTotal", "name": "TotalDevices", "type": "number", "isComputed": False},
            {"id": "fldOnline", "name": "OnlineDevices", "type": "number", "isComputed": False},
            {"id": "fldRate", "name": "OnlineRate", "type": "singleLineText", "isComputed": False},
        ],
        [],
    )

    with MockTeableServer(state) as srv:
        c = TeableClient(srv.base_url, "demo-token", sleep_fn=lambda _: None)
        r1 = sync_single_row(c, "tblSummary", {"TotalDevices": 120, "OnlineDevices": 118, "OnlineRate": "98.3%"})
        r2 = sync_single_row(c, "tblSummary", {"TotalDevices": 120, "OnlineDevices": 118, "OnlineRate": "98.3%"})
        r3 = sync_single_row(c, "tblSummary", {"TotalDevices": 120, "OnlineDevices": 119, "OnlineRate": "99.2%"})
        trash = state.metrics["record_trash_rows"]
        c.close()

    return {"run1": r1, "run2": r2, "run3": r3, "trash_rows": trash}


if __name__ == "__main__":
    res = run_demo()
    print("=== Case 05: Single-Row Summary In-Place PATCH ===")
    print("  Run 1 (init)      :", res["run1"])
    print("  Run 2 (no change) :", res["run2"])
    print("  Run 3 (updated)   :", res["run3"])
    print("  Total trash rows  :", res["trash_rows"])
