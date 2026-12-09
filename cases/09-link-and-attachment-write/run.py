# -*- coding: utf-8 -*-
"""
Case 09: Writing Link fields by target record ID and uploading local attachments
via POST /api/table/{tableId}/record/{recordId}/{fieldId}/uploadAttachment.
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from lib.mock_server import MockTeableServer, MockTeableState
from lib.teable_client import TeableClient


def run_demo():
    state = MockTeableState()
    state.create_table(
        "tblDevices",
        [{"id": "fldDevCode", "name": "DeviceCode", "type": "singleLineText", "isComputed": False}],
        [{"DeviceCode": "TURBINE-01"}],
    )
    state.create_table(
        "tblReports",
        [
            {"id": "fldTitle", "name": "Title", "type": "singleLineText", "isComputed": False},
            {"id": "fldDeviceLink", "name": "Device", "type": "link", "isComputed": False},
            {"id": "fldFile", "name": "ReportFile", "type": "attachment", "isComputed": False},
        ],
        [],
    )

    with MockTeableServer(state) as srv:
        c = TeableClient(srv.base_url, "demo-token", sleep_fn=lambda _: None)

        # Step 1: Look up target device recordId for Link field
        devices = c.list_records(
            "tblDevices",
            projection=["DeviceCode"],
            filter_obj={"conjunction": "and", "filterSet": [{"fieldId": "fldDevCode", "operator": "is", "value": "TURBINE-01"}]},
        )
        device_rec_id = devices[0]["id"]

        # Step 2: Create report record linked to device_rec_id
        create_res = c.create_records(
            "tblReports",
            [{"Title": "Monthly Inspection Report", "Device": {"id": device_rec_id}}],
            typecast=True,
        )
        report_rec_id = create_res["created_ids"][0]

        # Step 3: Upload local file to attachment cell via uploadAttachment
        tmp_fd, tmp_path = tempfile.mkstemp(prefix="inspection_", suffix=".txt")
        try:
            with os.fdopen(tmp_fd, "wb") as fh:
                fh.write(b"Inspection passed: all metrics nominal.\n")
            updated = c.upload_attachment_to_record(
                "tblReports",
                report_rec_id,
                "fldFile",
                tmp_path,
                content_type="text/plain",
            )
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

        c.close()

    return {
        "linked_device_id": device_rec_id,
        "report_record_id": report_rec_id,
        "attachments": updated["fields"].get("ReportFile", []),
    }


if __name__ == "__main__":
    res = run_demo()
    print("=== Case 09: Link Field & Attachment Upload ===")
    print("  Linked target device recId :", res["linked_device_id"])
    print("  Created report recId       :", res["report_record_id"])
    print("  Uploaded attachments       :", res["attachments"])
