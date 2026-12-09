# -*- coding: utf-8 -*-
"""
Case 01: Fixing AI-generated slow Teable apps (10-120s -> 1-2s initial load).

Compares:
  [Anti-Pattern] Serial queue + artificial sleep + repeated auth lookups +
                 full-table/all-column/archive reads + full reload after save.
  [Best Practice] Bounded concurrency (~6) + cached shared config +
                  server-side filter/pagination + projection[] + single-row update.
"""

import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from lib.mock_server import MockTeableServer, MockTeableState
from lib.teable_client import TeableClient


def _seed_app_tables(state):
    # Shared auth & settings tables
    state.create_table(
        "tblUsers",
        [{"id": "fldUser", "name": "Email", "type": "singleLineText", "isComputed": False},
         {"id": "fldRole", "name": "Role", "type": "singleSelect", "isComputed": False}],
        [{"Email": "ops@example.com", "Role": "Manager"} for _ in range(5)],
    )
    state.create_table(
        "tblStages",
        [{"id": "fldStage", "name": "Stage", "type": "singleLineText", "isComputed": False}],
        [{"Stage": s} for s in ("Open", "Approved", "Shipped", "Closed")],
    )

    # Wide working table: 40 columns, 300 rows (only 4 columns visible on first screen)
    wide_fields = [
        {"id": "fldOrderNo", "name": "OrderNo", "type": "singleLineText", "isComputed": False},
        {"id": "fldCust", "name": "Customer", "type": "singleLineText", "isComputed": False},
        {"id": "fldStatus", "name": "Status", "type": "singleSelect", "isComputed": False},
        {"id": "fldAmt", "name": "Amount", "type": "number", "isComputed": False},
    ]
    for i in range(1, 37):
        wide_fields.append(
            {"id": "fldExtra%02d" % i, "name": "DetailCol_%02d" % i, "type": "longText", "isComputed": False}
        )

    wide_rows = []
    for i in range(300):
        row = {
            "OrderNo": "PO-%05d" % i,
            "Customer": "Vendor-%02d" % (i % 15),
            "Status": "Open" if i % 5 == 0 else "Closed",
            "Amount": 1000 + i * 10,
        }
        for c in range(1, 37):
            row["DetailCol_%02d" % c] = "Long detail payload %d-%d " % (i, c) * 6
        wide_rows.append(row)

    state.create_table("tblOrdersWide", wide_fields, wide_rows)
    # Archive table: 600 rows, 40 columns (NOT visible on initial screen!)
    state.create_table("tblOrdersArchive", wide_fields, wide_rows + wide_rows)


def run_demo(fast=False):
    # In interactive CLI demo we use tiny simulated delays so the speedup is obvious in <1.5s.
    artificial_sleep = 0.002 if fast else 0.035

    state = MockTeableState()
    _seed_app_tables(state)

    with MockTeableServer(state) as srv:
        # --------------------------------------------------------------
        # 1) ANTI-PATTERN: Typical AI-generated slow app load + save
        # --------------------------------------------------------------
        state.reset_metrics()
        bad_client = TeableClient(srv.base_url, "demo-token", sleep_fn=lambda _: None)
        t0 = time.monotonic()

        def bad_auth_check():
            # Anti-pattern: re-reads user + role + settings before EVERY business query
            for _ in range(3):
                time.sleep(artificial_sleep)
                bad_client.list_records("tblUsers", page_size=50)
                time.sleep(artificial_sleep)
                bad_client.list_records("tblStages", page_size=50)

        # Anti-pattern: serial queue + artificial sleep + full wide table + full archive table
        bad_auth_check()
        time.sleep(artificial_sleep)
        all_orders = bad_client.list_records("tblOrdersWide", page_size=100)  # all 40 cols!
        bad_auth_check()
        time.sleep(artificial_sleep)
        _archive = bad_client.list_records("tblOrdersArchive", page_size=100)  # unused on screen!

        # Client-side filtering & slicing after downloading everything
        visible_bad = [r for r in all_orders if r["fields"].get("Status") == "Open"][:20]

        # Edit 1 row, then anti-pattern: reload ENTIRE table
        bad_client.update_record("tblOrdersWide", visible_bad[0]["id"], {"Amount": 9999})
        bad_auth_check()
        _reloaded = bad_client.list_records("tblOrdersWide", page_size=100)

        bad_elapsed_ms = (time.monotonic() - t0) * 1000.0
        bad_reqs = len(state.metrics["requests"])
        bad_kb = state.metrics["response_bytes"] / 1024.0
        bad_client.close()

        # --------------------------------------------------------------
        # 2) BEST PRACTICE: Fast, bounded-concurrency, on-demand app load
        # --------------------------------------------------------------
        state.reset_metrics()
        good_client = TeableClient(srv.base_url, "demo-token", sleep_fn=lambda _: None)
        t1 = time.monotonic()

        # Step A: Load shared metadata ONCE + first screen page in parallel (max_workers=6)
        # Only visible columns via projection[], server-side filter + take=20, skip archive!
        def fetch_users():
            return good_client.list_records("tblUsers", projection=["Email", "Role"], page_size=50, max_pages=1)

        def fetch_stages():
            return good_client.list_records("tblStages", projection=["Stage"], page_size=50, max_pages=1)

        def fetch_first_page():
            return good_client.list_records(
                "tblOrdersWide",
                projection=["OrderNo", "Customer", "Status", "Amount"],
                filter_obj={
                    "conjunction": "and",
                    "filterSet": [{"fieldId": "fldStatus", "operator": "is", "value": "Open"}],
                },
                page_size=20,
                max_pages=1,
            )

        with ThreadPoolExecutor(max_workers=6) as pool:
            f_users = pool.submit(fetch_users)
            f_stages = pool.submit(fetch_stages)
            f_page = pool.submit(fetch_first_page)
            _shared_cache = {"users": f_users.result(), "stages": f_stages.result()}
            visible_good = f_page.result()

        # Step B: Edit 1 row -> PATCH returns updated record, merge locally (0 full reload!)
        updated_rec = good_client.update_record(
            "tblOrdersWide", visible_good[0]["id"], {"Amount": 8888}
        )
        visible_good[0] = updated_rec

        good_elapsed_ms = (time.monotonic() - t1) * 1000.0
        good_reqs = len(state.metrics["requests"])
        good_kb = state.metrics["response_bytes"] / 1024.0
        good_client.close()

    return {
        "bad": {"requests": bad_reqs, "kb": round(bad_kb, 1), "elapsed_ms": round(bad_elapsed_ms, 1)},
        "good": {"requests": good_reqs, "kb": round(good_kb, 1), "elapsed_ms": round(good_elapsed_ms, 1)},
        "visible_rows": len(visible_good),
    }


if __name__ == "__main__":
    res = run_demo(fast=False)
    b, g = res["bad"], res["good"]
    print("=== Case 01: AI Slow App vs Fast App Best Practice ===")
    print("  [Anti-Pattern] requests=%3d | payload=%8.1f KB | elapsed=%7.1f ms" % (
        b["requests"], b["kb"], b["elapsed_ms"]
    ))
    print("  [BestPractice] requests=%3d | payload=%8.1f KB | elapsed=%7.1f ms" % (
        g["requests"], g["kb"], g["elapsed_ms"]
    ))
    print("  -> Requests reduced by %.1fx, payload reduced by %.1fx!" % (
        b["requests"] / max(1, g["requests"]),
        b["kb"] / max(0.1, g["kb"]),
    ))
