# -*- coding: utf-8 -*-
"""
End-to-end verification suite for all 9 Teable API Cookbook cases
plus Python 3.7 syntax compatibility checks.
"""

import ast
import glob
import importlib.util
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)


def _load_case_module(case_dir_name):
    script_path = os.path.join(ROOT, "cases", case_dir_name, "run.py")
    spec = importlib.util.spec_from_file_location("case_" + case_dir_name.replace("-", "_"), script_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestCookbook(unittest.TestCase):
    def test_python37_ast_compatibility(self):
        py_files = glob.glob(os.path.join(ROOT, "lib", "*.py")) + glob.glob(
            os.path.join(ROOT, "cases", "*", "*.py")
        )
        self.assertGreaterEqual(len(py_files), 12)
        for path in py_files:
            with open(path, "r", encoding="utf-8") as fh:
                src = fh.read()
            ast.parse(src, filename=path, feature_version=(3, 7))

    def test_case_01_app_fast_loading(self):
        mod = _load_case_module("01-app-fast-loading")
        res = mod.run_demo(fast=True)
        self.assertGreater(res["bad"]["requests"], res["good"]["requests"] * 4)
        self.assertGreater(res["bad"]["kb"], res["good"]["kb"] * 20)
        self.assertEqual(res["visible_rows"], 20)

    def test_case_02_read_pagination_and_projection(self):
        mod = _load_case_module("02-read-pagination-and-projection")
        res = mod.run_demo()
        self.assertEqual(res["total_rows"], 250)
        self.assertEqual(res["slim_rows"], 250)
        self.assertEqual(res["safe_projection"], ["AssetCode", "Region"])
        self.assertLess(res["slim_bytes"] * 5, res["full_bytes"])
        self.assertEqual(res["view_rows"], res["filtered_rows"])
        self.assertEqual(res["filtered_rows"], 63)

    def test_case_03_diff_sync_by_unique_key(self):
        mod = _load_case_module("03-diff-sync-by-unique-key")
        res = mod.run_demo()
        r1 = res["round1"]
        self.assertTrue(r1["success"])
        self.assertEqual((r1["created"], r1["updated"], r1["deleted"], r1["unchanged"]), (1, 1, 1, 1))
        self.assertEqual(res["dev02_manual_note_preserved"], "Important approval note")
        self.assertEqual(res["round2_empty_guard"]["warning"], "empty_source_skipped")
        self.assertTrue(res["round3_delete_blocked"]["delete_skipped_due_to_write_error"])
        self.assertEqual(res["final_row_count"], 3)

    def test_case_04_rpa_no_pk_and_dup_key_sync(self):
        mod = _load_case_module("04-rpa-no-pk-and-dup-key-sync")
        res = mod.run_demo()
        v, d = res["part_a_violent"], res["part_a_diff"]
        self.assertEqual(v["final_rows"], 80)
        self.assertEqual(d["final_rows"], 80)
        self.assertEqual(v["trash_rows"], 19 * 80)
        self.assertEqual(d["trash_rows"], 1)  # Only the 1 changed row at tick 10!
        b = res["part_b_dup_group"]
        self.assertEqual(b["summary"]["unchanged"], 2)
        self.assertEqual(b["summary"]["updated"], 1)
        self.assertEqual(b["summary"]["deleted"], 0)
        self.assertEqual(b["trash_rows"], 0)
        self.assertTrue(b["rec_ids_preserved"])
        self.assertEqual(b["manual_note_preserved"], "Keep-Me")

    def test_case_05_single_row_summary_update(self):
        mod = _load_case_module("05-single-row-summary-update")
        res = mod.run_demo()
        self.assertEqual(res["run1"]["action"], "created")
        self.assertEqual(res["run2"]["action"], "unchanged")
        self.assertEqual(res["run3"]["action"], "updated")
        self.assertEqual(res["trash_rows"], 0)

    def test_case_06_safe_batch_delete_and_breaker(self):
        mod = _load_case_module("06-safe-batch-delete-and-breaker")
        res = mod.run_demo()
        self.assertTrue(res["oversized_delete_got_414"])
        self.assertEqual(res["safe_deleted_count"], 150)
        self.assertTrue(res["breaker_tripped"])
        self.assertEqual(res["breaker_failed_batches"], 3)

    def test_case_07_metadata_preflight_and_sanitize(self):
        mod = _load_case_module("07-metadata-preflight-and-sanitize")
        res = mod.run_demo()
        self.assertTrue(res["preflight_result"]["success"])
        self.assertEqual(set(res["preflight_result"]["dropped_columns"]), {"GradeFormula", "OldRemovedCol"})
        self.assertEqual(res["sanitized_scores"], [None, None])
        self.assertTrue(res["fallback_403_result"]["success"])
        self.assertEqual(res["fallback_403_result"]["created"], 1)

    def test_case_08_http_session_and_smart_retry(self):
        mod = _load_case_module("08-http-session-and-smart-retry")
        res = mod.run_demo()
        self.assertTrue(res["400_no_retry"])
        self.assertEqual(res["429_503_recovered_calls"], 3)
        self.assertTrue(res["post_timeout_no_retry"])
        self.assertEqual(res["get_timeout_recovered_calls"], 2)

    def test_case_09_link_and_attachment_write(self):
        mod = _load_case_module("09-link-and-attachment-write")
        res = mod.run_demo()
        self.assertTrue(res["linked_device_id"].startswith("rec"))
        self.assertTrue(res["report_record_id"].startswith("rec"))
        self.assertEqual(len(res["attachments"]), 1)
        self.assertTrue(res["attachments"][0]["name"].startswith("inspection_"))


if __name__ == "__main__":
    unittest.main()
