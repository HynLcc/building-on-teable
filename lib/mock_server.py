# -*- coding: utf-8 -*-
"""
Local in-process Mock Teable HTTP server (Python 3.7+ stdlib only).

Simulates real Teable API constraints so every cookbook case can run offline
with zero tokens while faithfully reproducing production edge cases:
- GET /api/table/{tableId}/field (with optional 403 simulation)
- GET /api/table/{tableId}/record (take<=1000, projection 404 validation, cursor/skip, filter)
- POST /api/table/{tableId}/record (unknown/computed field rejection, fault injection)
- PATCH /api/table/{tableId}/record and /record/{recordId} (in-place update, 0 trash)
- DELETE /api/table/{tableId}/record (HTTP 414 URI limit, table_trash / record_trash metrics)
- POST /api/table/{tableId}/record/{recordId}/{fieldId}/uploadAttachment (multipart upload)
"""

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib import parse as urllib_parse


class MockTeableState(object):
    """Thread-safe in-memory store with trash & traffic telemetry."""

    def __init__(self):
        self.lock = threading.RLock()
        self.tables = {}
        self.rec_seq = 0
        self.att_seq = 0
        self.forbid_field_meta = set()  # table_ids returning 403 on GET /field
        self.faults = {}  # method -> list of ("status", code, body) | ("delay", seconds)
        self.metrics = {
            "requests": [],
            "table_trash_batches": 0,
            "record_trash_rows": 0,
            "response_bytes": 0,
        }

    def create_table(self, table_id, fields, initial_records=None, views=None):
        """
        Register a mock table.
        `fields`: list of dicts {"id": "fld...", "name": "...", "type": "...", "isComputed": bool}
        `views`: optional dict view_id -> predicate(record_fields) -> bool
        """
        with self.lock:
            self.tables[table_id] = {
                "fields": list(fields),
                "records": [],
                "views": dict(views or {}),
            }
            for row in (initial_records or []):
                self.rec_seq += 1
                rec_id = "rec%010d" % self.rec_seq
                self.tables[table_id]["records"].append({"id": rec_id, "fields": dict(row)})

    def reset_metrics(self):
        with self.lock:
            self.metrics["requests"] = []
            self.metrics["table_trash_batches"] = 0
            self.metrics["record_trash_rows"] = 0
            self.metrics["response_bytes"] = 0

    def inject_fault(self, method, fault):
        with self.lock:
            self.faults.setdefault(method.upper(), []).append(fault)

    def _pop_fault(self, method):
        with self.lock:
            q = self.faults.get(method.upper())
            if q:
                return q.pop(0)
            return None

    def get_records_snapshot(self, table_id):
        with self.lock:
            return [
                {"id": r["id"], "fields": dict(r["fields"])}
                for r in self.tables[table_id]["records"]
            ]


def _make_handler(state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            # Silence default stderr access logs during demos/tests
            return

        def _send_json(self, code, payload, extra_headers=None):
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            with state.lock:
                state.metrics["response_bytes"] += len(raw)
            try:
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                for k, v in (extra_headers or {}).items():
                    self.send_header(k, str(v))
                self.end_headers()
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                return

        def _read_json_body(self):
            length = int(self.headers.get("Content-Length", "0") or 0)
            raw = self.rfile.read(length) if length > 0 else b""
            return json.loads(raw.decode("utf-8")) if raw else {}

        def _check_auth_and_fault(self, method):
            auth = self.headers.get("Authorization", "")
            if not auth.startswith("Bearer ") or len(auth.split(" ", 1)[1].strip()) == 0:
                self._send_json(401, {"message": "Unauthorized"})
                return False
            fault = state._pop_fault(method)
            if fault is not None:
                kind = fault[0]
                if kind == "status":
                    code = fault[1]
                    msg = fault[2] if len(fault) > 2 else "Injected error"
                    hdrs = fault[3] if len(fault) > 3 else None
                    self._send_json(code, {"message": msg}, extra_headers=hdrs)
                    return False
                elif kind == "delay":
                    time.sleep(fault[1])
            return True

        def _record_req(self, method, path):
            with state.lock:
                state.metrics["requests"].append((method, path))

        def do_GET(self):
            parsed = urllib_parse.urlsplit(self.path)
            self._record_req("GET", parsed.path)
            if not self._check_auth_and_fault("GET"):
                return

            # GET /api/table/{tableId}/field
            m_field = re.match(r"^/api/table/([^/]+)/field$", parsed.path)
            if m_field:
                table_id = m_field.group(1)
                with state.lock:
                    if table_id in state.forbid_field_meta:
                        self._send_json(403, {"message": "Forbidden: missing field|read permission"})
                        return
                    tbl = state.tables.get(table_id)
                    if not tbl:
                        self._send_json(404, {"message": "Table not found"})
                        return
                    fields = list(tbl["fields"])
                self._send_json(200, fields)
                return

            # GET /api/table/{tableId}/record
            m_rec = re.match(r"^/api/table/([^/]+)/record$", parsed.path)
            if m_rec:
                table_id = m_rec.group(1)
                qs = urllib_parse.parse_qs(parsed.query)
                take = int(qs.get("take", ["100"])[0])
                if take < 1 or take > 1000:
                    self._send_json(400, {"message": "Can't take more than 1000 records"})
                    return
                skip = int(qs.get("skip", ["0"])[0])
                cursor = qs.get("cursor", [None])[0]
                if cursor:
                    try:
                        skip = int(cursor.split(":", 1)[1])
                    except Exception:
                        self._send_json(400, {"message": "Invalid cursor"})
                        return
                view_id = qs.get("viewId", [None])[0]
                ignore_view = qs.get("ignoreViewQuery", ["false"])[0].lower() == "true"
                projection = qs.get("projection[]") or qs.get("projection")
                filter_raw = qs.get("filter", [None])[0]

                with state.lock:
                    tbl = state.tables.get(table_id)
                    if not tbl:
                        self._send_json(404, {"message": "Table not found"})
                        return
                    all_field_names = {f["name"] for f in tbl["fields"]}
                    all_field_ids = {f["id"] for f in tbl["fields"]}
                    if projection:
                        for col in projection:
                            if col not in all_field_names and col not in all_field_ids:
                                self._send_json(404, {"message": "Field %s not found" % col})
                                return
                    rows = list(tbl["records"])
                    if view_id and not ignore_view and view_id in tbl["views"]:
                        pred = tbl["views"][view_id]
                        rows = [r for r in rows if pred(r["fields"])]

                if filter_raw:
                    try:
                        flt = json.loads(filter_raw)
                        for cond in flt.get("filterSet", []):
                            fid = cond.get("fieldId")
                            op = cond.get("operator")
                            val = cond.get("value")
                            # Resolve field id -> name
                            fname = fid
                            with state.lock:
                                for f in state.tables[table_id]["fields"]:
                                    if f["id"] == fid or f["name"] == fid:
                                        fname = f["name"]
                                        break
                            if op == "is":
                                rows = [r for r in rows if r["fields"].get(fname) == val]
                            elif op == "contains":
                                rows = [r for r in rows if str(val) in str(r["fields"].get(fname, ""))]
                    except Exception:
                        self._send_json(400, {"message": "Invalid filter JSON"})
                        return

                page = rows[skip : skip + take]
                out_records = []
                for r in page:
                    if projection:
                        proj_set = set(projection)
                        fdict = {k: v for k, v in r["fields"].items() if k in proj_set}
                    else:
                        fdict = dict(r["fields"])
                    out_records.append({"id": r["id"], "fields": fdict})

                resp = {"records": out_records}
                if skip + take < len(rows):
                    resp["nextCursor"] = "offset:%d" % (skip + take)
                self._send_json(200, resp)
                return

            self._send_json(404, {"message": "Route not found"})

        def do_POST(self):
            parsed = urllib_parse.urlsplit(self.path)
            self._record_req("POST", parsed.path)
            if not self._check_auth_and_fault("POST"):
                return

            # POST /api/table/{tableId}/record/{recordId}/{fieldId}/uploadAttachment
            m_att = re.match(r"^/api/table/([^/]+)/record/([^/]+)/([^/]+)/uploadAttachment$", parsed.path)
            if m_att:
                table_id, record_id, field_id = m_att.group(1), m_att.group(2), m_att.group(3)
                length = int(self.headers.get("Content-Length", "0") or 0)
                raw = self.rfile.read(length) if length > 0 else b""
                m_fn = re.search(rb'filename="([^"]+)"', raw)
                filename = m_fn.group(1).decode("utf-8", errors="replace") if m_fn else "upload.bin"
                with state.lock:
                    tbl = state.tables.get(table_id)
                    if not tbl:
                        self._send_json(404, {"message": "Table not found"})
                        return
                    fname = None
                    for f in tbl["fields"]:
                        if f["id"] == field_id or f["name"] == field_id:
                            fname = f["name"]
                            break
                    if not fname:
                        self._send_json(404, {"message": "Attachment field not found"})
                        return
                    target_rec = None
                    for r in tbl["records"]:
                        if r["id"] == record_id:
                            target_rec = r
                            break
                    if not target_rec:
                        self._send_json(404, {"message": "Record not found"})
                        return
                    state.att_seq += 1
                    att_obj = {
                        "id": "act%08d" % state.att_seq,
                        "name": filename,
                        "size": len(raw),
                        "token": "tok%08d" % state.att_seq,
                    }
                    cur = list(target_rec["fields"].get(fname) or [])
                    cur.append(att_obj)
                    target_rec["fields"][fname] = cur
                    out = {"id": target_rec["id"], "fields": dict(target_rec["fields"])}
                self._send_json(201, out)
                return

            # POST /api/table/{tableId}/record
            m_rec = re.match(r"^/api/table/([^/]+)/record$", parsed.path)
            if m_rec:
                table_id = m_rec.group(1)
                body = self._read_json_body()
                rows = body.get("records", [])
                with state.lock:
                    tbl = state.tables.get(table_id)
                    if not tbl:
                        self._send_json(404, {"message": "Table not found"})
                        return
                    all_names = {f["name"] for f in tbl["fields"]}
                    computed_names = {f["name"] for f in tbl["fields"] if f.get("isComputed")}
                    for item in rows:
                        for k in (item.get("fields") or {}).keys():
                            if k not in all_names:
                                self._send_json(404, {"message": "Field '%s' does not exist" % k})
                                return
                            if k in computed_names:
                                self._send_json(400, {"message": "Field '%s' is computed (read-only)" % k})
                                return
                    created = []
                    for item in rows:
                        state.rec_seq += 1
                        rec_id = "rec%010d" % state.rec_seq
                        rec = {"id": rec_id, "fields": dict(item.get("fields") or {})}
                        tbl["records"].append(rec)
                        created.append({"id": rec_id, "fields": dict(rec["fields"])})
                self._send_json(201, {"records": created})
                return

            self._send_json(404, {"message": "Route not found"})

        def do_PATCH(self):
            parsed = urllib_parse.urlsplit(self.path)
            self._record_req("PATCH", parsed.path)
            if not self._check_auth_and_fault("PATCH"):
                return

            # PATCH /api/table/{tableId}/record/{recordId}
            m_one = re.match(r"^/api/table/([^/]+)/record/([^/]+)$", parsed.path)
            if m_one:
                table_id, record_id = m_one.group(1), m_one.group(2)
                body = self._read_json_body()
                new_fields = (body.get("record") or {}).get("fields") or {}
                with state.lock:
                    tbl = state.tables.get(table_id)
                    if not tbl:
                        self._send_json(404, {"message": "Table not found"})
                        return
                    all_names = {f["name"] for f in tbl["fields"]}
                    computed_names = {f["name"] for f in tbl["fields"] if f.get("isComputed")}
                    for k in new_fields.keys():
                        if k not in all_names:
                            self._send_json(404, {"message": "Field '%s' does not exist" % k})
                            return
                        if k in computed_names:
                            self._send_json(400, {"message": "Field '%s' is computed (read-only)" % k})
                            return
                    for r in tbl["records"]:
                        if r["id"] == record_id:
                            r["fields"].update(new_fields)
                            self._send_json(200, {"id": r["id"], "fields": dict(r["fields"])})
                            return
                self._send_json(404, {"message": "Record not found"})
                return

            # PATCH /api/table/{tableId}/record (batch update)
            m_batch = re.match(r"^/api/table/([^/]+)/record$", parsed.path)
            if m_batch:
                table_id = m_batch.group(1)
                body = self._read_json_body()
                updates = body.get("records", [])
                with state.lock:
                    tbl = state.tables.get(table_id)
                    if not tbl:
                        self._send_json(404, {"message": "Table not found"})
                        return
                    all_names = {f["name"] for f in tbl["fields"]}
                    computed_names = {f["name"] for f in tbl["fields"] if f.get("isComputed")}
                    rec_map = {r["id"]: r for r in tbl["records"]}
                    for item in updates:
                        for k in (item.get("fields") or {}).keys():
                            if k not in all_names:
                                self._send_json(404, {"message": "Field '%s' does not exist" % k})
                                return
                            if k in computed_names:
                                self._send_json(400, {"message": "Field '%s' is computed (read-only)" % k})
                                return
                    updated = []
                    for item in updates:
                        rec = rec_map.get(item.get("id"))
                        if rec is not None:
                            rec["fields"].update(item.get("fields") or {})
                            updated.append({"id": rec["id"], "fields": dict(rec["fields"])})
                self._send_json(200, {"records": updated})
                return

            self._send_json(404, {"message": "Route not found"})

        def do_DELETE(self):
            parsed = urllib_parse.urlsplit(self.path)
            self._record_req("DELETE", parsed.path)
            if not self._check_auth_and_fault("DELETE"):
                return

            if len(self.path) > 4096:
                self._send_json(414, {"message": "URI Too Long (reduce DELETE batch size to <= 100)"})
                return

            m_del = re.match(r"^/api/table/([^/]+)/record$", parsed.path)
            if m_del:
                table_id = m_del.group(1)
                qs = urllib_parse.parse_qs(parsed.query)
                rec_ids = qs.get("recordIds[]") or qs.get("recordIds") or []
                if len(rec_ids) > 200:
                    self._send_json(414, {"message": "Too many recordIds in single DELETE (>200)"})
                    return
                id_set = set(rec_ids)
                with state.lock:
                    tbl = state.tables.get(table_id)
                    if not tbl:
                        self._send_json(404, {"message": "Table not found"})
                        return
                    before = len(tbl["records"])
                    tbl["records"] = [r for r in tbl["records"] if r["id"] not in id_set]
                    removed = before - len(tbl["records"])
                    if removed > 0:
                        state.metrics["table_trash_batches"] += 1
                        state.metrics["record_trash_rows"] += removed
                self._send_json(200, {"deleted": removed})
                return

            self._send_json(404, {"message": "Route not found"})

    return Handler


class MockTeableServer(object):
    """Context manager wrapping a local mock Teable HTTP server."""

    def __init__(self, state=None):
        self.state = state if state is not None else MockTeableState()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(self.state))
        self._thread = None

    @property
    def base_url(self):
        host, port = self._server.server_address
        return "http://%s:%d" % (host, port)

    def start(self):
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._server.shutdown()
        self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def __enter__(self):
        return self.start()

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop()
