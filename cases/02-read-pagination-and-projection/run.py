# -*- coding: utf-8 -*-
"""
Case 02: Safe pagination (cursor/take), projection payload reduction, viewId & server filter.
Supports both offline mock mode (default) and read-only `--live` mode.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from lib.mock_server import MockTeableServer, MockTeableState
from lib.teable_client import TeableClient


def run_demo():
    state = MockTeableState()
    fields = [
        {"id": "fldCode", "name": "AssetCode", "type": "singleLineText", "isComputed": False},
        {"id": "fldRegion", "name": "Region", "type": "singleSelect", "isComputed": False},
        {"id": "fldNotes", "name": "HugeAuditLog", "type": "longText", "isComputed": False},
    ]
    rows = [
        {
            "AssetCode": "DEV-%04d" % i,
            "Region": "South" if i % 4 == 0 else "North",
            "HugeAuditLog": ("History log entry #%d; " % i) * 30,
        }
        for i in range(250)
    ]
    state.create_table(
        "tblAssets",
        fields,
        rows,
        views={"viwSouthOnly": lambda f: f.get("Region") == "South"},
    )

    with MockTeableServer(state) as srv:
        client = TeableClient(srv.base_url, "demo-token", sleep_fn=lambda _: None)

        # 1) Full-column read (no projection)
        state.reset_metrics()
        all_rows = client.list_records("tblAssets", page_size=100, use_cursor=True)
        full_bytes = state.metrics["response_bytes"]

        # 2) Projection read (validated via GET /field first!)
        state.reset_metrics()
        meta = client.fetch_field_meta_safe("tblAssets")
        safe_proj = [c for c in ["AssetCode", "Region", "DeletedCol"] if c in meta["all_names"]]
        slim_rows = client.list_records("tblAssets", projection=safe_proj, page_size=100, use_cursor=True)
        slim_bytes = state.metrics["response_bytes"]

        # 3) View-scoped read vs server-side filter read
        view_rows = client.list_records("tblAssets", view_id="viwSouthOnly", projection=safe_proj, page_size=100)
        filtered_rows = client.list_records(
            "tblAssets",
            projection=safe_proj,
            filter_obj={"conjunction": "and", "filterSet": [{"fieldId": "fldRegion", "operator": "is", "value": "South"}]},
            page_size=100,
        )
        client.close()

    return {
        "total_rows": len(all_rows),
        "slim_rows": len(slim_rows),
        "safe_projection": safe_proj,
        "full_bytes": full_bytes,
        "slim_bytes": slim_bytes,
        "view_rows": len(view_rows),
        "filtered_rows": len(filtered_rows),
    }


def run_live():
    base_url = os.environ["TEABLE_BASE_URL"]
    token = os.environ["TEABLE_TOKEN"]
    table_id = os.environ["TEABLE_TABLE_ID"]
    client = TeableClient(base_url, token)
    meta = client.fetch_field_meta_safe(table_id)
    proj = sorted(list(meta["all_names"]))[:3] if meta["ok"] else None
    rows = client.list_records(table_id, projection=proj, page_size=100, max_pages=2)
    print("Live read OK: %d records (projection=%s)" % (len(rows), proj))
    client.close()


if __name__ == "__main__":
    if "--live" in sys.argv:
        run_live()
    else:
        res = run_demo()
        print("=== Case 02: Pagination & Projection ===")
        print("  Total rows read (cursor) : %d" % res["total_rows"])
        print("  Validated projection     : %s (unknown col stripped safely)" % res["safe_projection"])
        print("  Payload size             : %d bytes -> %d bytes (%.1fx smaller)" % (
            res["full_bytes"], res["slim_bytes"], res["full_bytes"] / max(1, res["slim_bytes"])
        ))
        print("  View-scoped / Filtered   : %d / %d rows" % (res["view_rows"], res["filtered_rows"]))
