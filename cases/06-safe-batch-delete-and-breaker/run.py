# -*- coding: utf-8 -*-
"""
Case 06: Safe batch delete (100/batch avoids HTTP 414) + 3-consecutive-batch circuit breaker.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from lib.mock_server import MockTeableServer, MockTeableState
from lib.teable_client import TeableAPIError, TeableClient


def run_demo():
    state = MockTeableState()
    state.create_table(
        "tblCleanup",
        [{"id": "fldName", "name": "Name", "type": "singleLineText", "isComputed": False}],
        [{"Name": "old-%d" % i} for i in range(250)],
    )

    with MockTeableServer(state) as srv:
        c = TeableClient(srv.base_url, "demo-token", max_retries=0, circuit_breaker_threshold=3, sleep_fn=lambda _: None)
        all_ids = [r["id"] for r in c.list_records("tblCleanup", page_size=300)]

        # 1) Anti-pattern: trying to delete all 250 IDs in one DELETE URL -> HTTP 414
        got_414 = False
        try:
            c.request("DELETE", "/table/tblCleanup/record", params={"recordIds": all_ids})
        except TeableAPIError as exc:
            got_414 = exc.status_code == 414

        # 2) Best practice: safe 100/batch delete (deletes first 150 in 2 clean batches)
        safe_res = c.delete_records("tblCleanup", all_ids[:150], batch_size=100)

        # 3) Circuit breaker demo: remaining 100 IDs split into 5 batches of 20;
        #    inject 5 consecutive 503s -> breaker trips at batch 3 (stops early!)
        for _ in range(5):
            state.inject_fault("DELETE", ("status", 503, "Service temporarily unavailable"))
        breaker_res = c.delete_records("tblCleanup", all_ids[150:], batch_size=20)
        c.close()

    return {
        "oversized_delete_got_414": got_414,
        "safe_deleted_count": len(safe_res["deleted_ids"]),
        "breaker_tripped": breaker_res["circuit_broken"],
        "breaker_failed_batches": len(breaker_res["failed_batches"]),
    }


if __name__ == "__main__":
    res = run_demo()
    print("=== Case 06: Safe Batch Delete & Circuit Breaker ===")
    print("  250 IDs in 1 DELETE got HTTP 414 :", res["oversized_delete_got_414"])
    print("  Safe 100/batch deleted count     :", res["safe_deleted_count"])
    print("  Circuit breaker tripped at 3     :", res["breaker_tripped"], "(failed_batches=%d)" % res["breaker_failed_batches"])
