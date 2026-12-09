# -*- coding: utf-8 -*-
"""
Case 08: HTTP Session reuse & smart retry matrix:
  - 400 Bad Request -> NO retry (1 call)
  - 503 / 429       -> retries with backoff and succeeds
  - POST timeout    -> NO retry (prevents duplicate inserts!)
  - GET timeout     -> retries safely and succeeds
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from lib.mock_server import MockTeableServer, MockTeableState
from lib.teable_client import TeableAPIError, TeableClient


def run_demo():
    state = MockTeableState()
    state.create_table(
        "tblRetry",
        [{"id": "fldName", "name": "Name", "type": "singleLineText", "isComputed": False}],
        [{"Name": "seed"}],
    )

    with MockTeableServer(state) as srv:
        c = TeableClient(
            srv.base_url,
            "demo-token",
            timeout=0.15,
            max_retries=2,
            backoff_base=0.01,
            sleep_fn=lambda _: None,
        )

        # 1) 400 -> MUST NOT retry
        state.reset_metrics()
        state.inject_fault("GET", ("status", 400, "Bad parameter"))
        err_400 = False
        try:
            c.list_records("tblRetry")
        except TeableAPIError as exc:
            err_400 = exc.status_code == 400
        calls_400 = len(state.metrics["requests"])

        # 2) 429 + 503 -> retries and recovers on 3rd attempt
        state.reset_metrics()
        state.inject_fault("GET", ("status", 429, "Too Many Requests", {"Retry-After": "0.01"}))
        state.inject_fault("GET", ("status", 503, "Backend busy"))
        rows_recovered = c.list_records("tblRetry")
        calls_503 = len(state.metrics["requests"])

        # 3) POST timeout -> MUST NOT retry (avoids duplicate inserts!)
        state.reset_metrics()
        state.inject_fault("POST", ("delay", 0.30))
        post_timed_out = False
        try:
            c.request("POST", "/table/tblRetry/record", json_body={"records": [{"fields": {"Name": "once"}}]})
        except TeableAPIError as exc:
            post_timed_out = exc.is_timeout
        calls_post_timeout = len(state.metrics["requests"])

        # 4) GET timeout -> idempotent, retries and succeeds!
        state.reset_metrics()
        state.inject_fault("GET", ("delay", 0.30))
        rows_after_get_timeout = c.list_records("tblRetry")
        calls_get_timeout = len(state.metrics["requests"])

        c.close()

    return {
        "400_no_retry": (err_400 and calls_400 == 1),
        "429_503_recovered_calls": calls_503,
        "post_timeout_no_retry": (post_timed_out and calls_post_timeout == 1),
        "get_timeout_recovered_calls": calls_get_timeout,
        "recovered_rows": len(rows_recovered) + len(rows_after_get_timeout),
    }


if __name__ == "__main__":
    res = run_demo()
    print("=== Case 08: Smart HTTP Retry Matrix ===")
    print("  400 rejected without retry     :", res["400_no_retry"])
    print("  429 + 503 recovered (attempts) :", res["429_503_recovered_calls"])
    print("  POST timeout NOT retried       :", res["post_timeout_no_retry"])
    print("  GET timeout retried & recovered:", res["get_timeout_recovered_calls"])
