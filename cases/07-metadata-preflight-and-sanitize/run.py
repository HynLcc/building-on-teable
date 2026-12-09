# -*- coding: utf-8 -*-
"""
Case 07: Field metadata preflight (drop unknown & computed cols), 403 graceful fallback,
and empty-string / NaN write sanitization.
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
        {"id": "fldCode", "name": "Code", "type": "singleLineText", "isComputed": False},
        {"id": "fldScore", "name": "Score", "type": "number", "isComputed": False},
        {"id": "fldFormula", "name": "GradeFormula", "type": "formula", "isComputed": True},
    ]
    state.create_table("tblPreflight", fields, [])
    state.create_table("tblNoFieldPerm", fields, [])
    state.forbid_field_meta.add("tblNoFieldPerm")

    with MockTeableServer(state) as srv:
        c = TeableClient(srv.base_url, "demo-token", sleep_fn=lambda _: None)

        # 1) Source contains an unknown column, a read-only formula column, plus "" and NaN values!
        dirty_source = [
            {
                "Code": "A-01",
                "Score": float("nan"),
                "GradeFormula": "A+",      # isComputed -> must be dropped
                "OldRemovedCol": "legacy", # does not exist -> must be dropped
            },
            {
                "Code": "A-02",
                "Score": "   ",            # whitespace-only -> sanitized to None
                "GradeFormula": "B",
                "OldRemovedCol": "legacy",
            },
        ]
        res_preflight = sync_by_unique_key(c, "tblPreflight", dirty_source, unique_fields=["Code"])
        stored_rows = state.get_records_snapshot("tblPreflight")

        # 2) Token lacks field|read (403) -> gracefully degrades and still syncs valid columns!
        res_403 = sync_by_unique_key(
            c,
            "tblNoFieldPerm",
            [{"Code": "B-01", "Score": 95}],
            unique_fields=["Code"],
        )
        c.close()

    return {
        "preflight_result": res_preflight,
        "sanitized_scores": [r["fields"].get("Score") for r in stored_rows],
        "fallback_403_result": res_403,
    }


if __name__ == "__main__":
    res = run_demo()
    print("=== Case 07: Metadata Preflight, 403 Fallback & Sanitization ===")
    print("  Preflight sync     :", res["preflight_result"])
    print("  Sanitized scores   :", res["sanitized_scores"], "(NaN and blank -> None)")
    print("  403 fallback sync  :", res["fallback_403_result"])
