# -*- coding: utf-8 -*-
"""
Production-hardened Teable REST API client (Python 3.7+ compatible).

Design highlights:
- Connection reuse via requests.Session() (graceful stdlib urllib fallback).
- Smart retry policy: retries 429/500/502/503/504, connection errors, and
  GET/PATCH/DELETE timeouts; NEVER retries 4xx (except 429) or POST timeouts
  (to prevent duplicate record creation).
- Consecutive-batch circuit breaker (default threshold = 3).
- Safe batch sizes: GET take <= 1000, POST/PATCH <= 200, DELETE <= 100 (max 200
  to avoid HTTP 414 URI Too Long and backend trash/memory spikes).
- Optional field metadata pre-fetch (GET /api/table/{tableId}/field) to filter
  unknown and computed columns and build safe `projection` lists.
"""

import json
import math
import os
import socket
import ssl
import time
import uuid

try:
    import requests
    _HAS_REQUESTS = True
except ImportError:
    requests = None
    _HAS_REQUESTS = False

from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request


RETRYABLE_STATUS_CODES = (429, 500, 502, 503, 504)
DEFAULT_BATCH_WRITE_SIZE = 200
DEFAULT_BATCH_DELETE_SIZE = 100
MAX_PAGE_SIZE = 1000
DEFAULT_CIRCUIT_BREAKER_THRESHOLD = 3


class TeableAPIError(RuntimeError):
    """Raised when a Teable REST API request fails."""

    def __init__(self, message, status_code=None, body=None, is_timeout=False):
        super(TeableAPIError, self).__init__(message)
        self.status_code = status_code
        self.body = body
        self.is_timeout = is_timeout


def sanitize_write_value(value):
    """Normalize empty strings / NaN / Inf to None before writing to Teable."""
    if value is None:
        return None
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped or stripped.lower() in ("nan", "none", "null"):
            return None
        return value
    return value


def sanitize_fields(fields_dict):
    """Return a copy of fields_dict with values sanitized for Teable writes."""
    cleaned = {}
    for k, v in (fields_dict or {}).items():
        cleaned[k] = sanitize_write_value(v)
    return cleaned


def _should_retry_http(method, status_code, is_timeout, is_conn_error):
    """Decide whether a failed HTTP call is safe and useful to retry."""
    method_upper = (method or "GET").upper()
    if status_code is not None:
        # Never retry client errors except 429 Too Many Requests.
        return status_code in RETRYABLE_STATUS_CODES
    if is_timeout:
        # Never retry POST timeout: the server may have already inserted the batch.
        return method_upper in ("GET", "PATCH", "DELETE", "PUT")
    if is_conn_error:
        return method_upper in ("GET", "PATCH", "DELETE", "PUT")
    return False


def _encode_query_params(params):
    """Encode Teable query params, supporting array params like projection[] / recordIds[]."""
    if not params:
        return ""
    pairs = []
    for key, val in params.items():
        if val is None:
            continue
        if isinstance(val, (list, tuple)):
            arr_key = key if key.endswith("[]") else key + "[]"
            for item in val:
                pairs.append((arr_key, str(item)))
        elif isinstance(val, bool):
            pairs.append((key, "true" if val else "false"))
        elif isinstance(val, dict):
            pairs.append((key, json.dumps(val, ensure_ascii=False)))
        else:
            pairs.append((key, str(val)))
    return urllib_parse.urlencode(pairs)


def _build_multipart_body(field_name, filename, file_bytes, content_type="application/octet-stream"):
    boundary = "----TeableCookbook" + uuid.uuid4().hex
    crlf = b"\r\n"
    parts = [
        ("--" + boundary).encode("utf-8"),
        ('Content-Disposition: form-data; name="%s"; filename="%s"' % (field_name, filename)).encode("utf-8"),
        ("Content-Type: " + content_type).encode("utf-8"),
        b"",
        file_bytes,
        ("--" + boundary + "--").encode("utf-8"),
        b"",
    ]
    body = crlf.join(parts)
    return body, "multipart/form-data; boundary=" + boundary


class TeableClient(object):
    """Lightweight, resilient Teable HTTP client."""

    def __init__(
        self,
        base_url,
        token,
        timeout=30.0,
        max_retries=2,
        backoff_base=0.5,
        verify_ssl=True,
        circuit_breaker_threshold=DEFAULT_CIRCUIT_BREAKER_THRESHOLD,
        sleep_fn=None,
    ):
        self.base_url = base_url.rstrip("/")
        if self.base_url.endswith("/api"):
            self.api_root = self.base_url
        else:
            self.api_root = self.base_url + "/api"
        self.token = token
        self.timeout = float(timeout)
        self.max_retries = int(max_retries)
        self.backoff_base = float(backoff_base)
        self.verify_ssl = bool(verify_ssl)
        self.circuit_breaker_threshold = int(circuit_breaker_threshold)
        self._sleep = sleep_fn if sleep_fn is not None else time.sleep
        self._session = requests.Session() if _HAS_REQUESTS else None
        if self._session is not None and (
            self.base_url.startswith("http://127.0.0.1") or self.base_url.startswith("http://localhost")
        ):
            self._session.trust_env = False
        self.stats = {
            "http_calls": 0,
            "retries": 0,
        }

    def close(self):
        if self._session is not None:
            self._session.close()

    def _headers(self, extra=None):
        h = {
            "Authorization": "Bearer " + self.token,
            "Accept": "application/json",
        }
        if extra:
            h.update(extra)
        return h

    def _send_once(self, method, url, json_body=None, raw_body=None, extra_headers=None):
        self.stats["http_calls"] += 1
        headers = self._headers(extra_headers)
        if json_body is not None:
            headers.setdefault("Content-Type", "application/json")

        if self._session is not None:
            try:
                resp = self._session.request(
                    method=method,
                    url=url,
                    headers=headers,
                    json=json_body,
                    data=raw_body,
                    timeout=self.timeout,
                    verify=self.verify_ssl,
                )
            except requests.exceptions.Timeout as exc:
                return None, None, str(exc), True, False
            except requests.exceptions.ConnectionError as exc:
                return None, None, str(exc), False, True
            except requests.exceptions.RequestException as exc:
                return None, None, str(exc), False, False
            text = resp.text or ""
            return resp.status_code, resp.headers, text, False, False

        # Fallback to stdlib urllib (zero third-party dependency mode)
        payload = raw_body
        if json_body is not None:
            payload = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        req = urllib_request.Request(url=url, data=payload, headers=headers, method=method)
        ctx = None
        if url.startswith("https://") and not self.verify_ssl:
            ctx = ssl._create_unverified_context()
        try:
            with urllib_request.urlopen(req, timeout=self.timeout, context=ctx) as resp:
                text = resp.read().decode("utf-8", errors="replace")
                return resp.getcode(), dict(resp.headers.items()), text, False, False
        except urllib_error.HTTPError as exc:
            err_text = ""
            try:
                err_text = exc.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            code = exc.code
            hdrs = dict(exc.headers.items()) if exc.headers else {}
            try:
                exc.close()
            except Exception:
                pass
            return code, hdrs, err_text, False, False
        except socket.timeout as exc:
            return None, None, str(exc), True, False
        except urllib_error.URLError as exc:
            if isinstance(exc.reason, socket.timeout):
                return None, None, str(exc), True, False
            return None, None, str(exc), False, True

    def request(self, method, path, params=None, json_body=None, raw_body=None, extra_headers=None):
        url = self.api_root + (path if path.startswith("/") else "/" + path)
        qs = _encode_query_params(params)
        if qs:
            url = url + ("&" if "?" in url else "?") + qs

        attempt = 0
        while True:
            status, headers, text, is_timeout, is_conn_error = self._send_once(
                method, url, json_body=json_body, raw_body=raw_body, extra_headers=extra_headers
            )
            if status is not None and 200 <= status < 300:
                if not text.strip():
                    return {}
                try:
                    return json.loads(text)
                except ValueError:
                    return {"raw": text}

            can_retry = attempt < self.max_retries and _should_retry_http(
                method, status, is_timeout, is_conn_error
            )
            if not can_retry:
                msg = "%s %s failed (status=%s, timeout=%s): %s" % (
                    method, path, status, is_timeout, text[:300]
                )
                raise TeableAPIError(msg, status_code=status, body=text, is_timeout=is_timeout)

            delay = self.backoff_base * (2 ** attempt)
            if headers:
                retry_after = headers.get("Retry-After") or headers.get("retry-after")
                if retry_after:
                    try:
                        delay = max(delay, float(retry_after))
                    except ValueError:
                        pass
            self.stats["retries"] += 1
            attempt += 1
            self._sleep(delay)

    # ------------------------------------------------------------------
    # Field metadata
    # ------------------------------------------------------------------
    def get_fields(self, table_id):
        """Fetch field definitions: GET /api/table/{tableId}/field."""
        data = self.request("GET", "/table/%s/field" % table_id)
        if isinstance(data, list):
            return data
        return data.get("fields", [])

    def fetch_field_meta_safe(self, table_id):
        """
        Best-effort field metadata lookup.
        Returns dict {"ok": bool, "all_names": set, "writable_names": set,
        "computed_names": set, "by_name": dict, "error": str|None}.
        On 403 or transient failure, returns ok=False so callers can degrade gracefully.
        """
        try:
            fields = self.get_fields(table_id)
        except TeableAPIError as exc:
            return {
                "ok": False,
                "all_names": set(),
                "writable_names": set(),
                "computed_names": set(),
                "by_name": {},
                "error": str(exc),
            }
        all_names = set()
        writable = set()
        computed = set()
        by_name = {}
        for f in fields:
            name = f.get("name")
            if not name:
                continue
            all_names.add(name)
            by_name[name] = f
            if f.get("isComputed"):
                computed.add(name)
            else:
                writable.add(name)
        return {
            "ok": True,
            "all_names": all_names,
            "writable_names": writable,
            "computed_names": computed,
            "by_name": by_name,
            "error": None,
        }

    # ------------------------------------------------------------------
    # Read records (pagination + projection + viewId + filter)
    # ------------------------------------------------------------------
    def list_records(
        self,
        table_id,
        view_id=None,
        ignore_view_query=False,
        projection=None,
        filter_obj=None,
        field_key_type="name",
        cell_format="json",
        page_size=200,
        use_cursor=True,
        max_pages=500,
    ):
        """
        Paginate through a table safely (take <= 1000).
        Prefers keyset `cursor` pagination when returned by the server, falling
        back to `skip` when `nextCursor` is absent.
        """
        take = max(1, min(int(page_size), MAX_PAGE_SIZE))
        records = []
        cursor = None
        skip = 0

        for _ in range(max_pages):
            params = {
                "take": take,
                "fieldKeyType": field_key_type,
                "cellFormat": cell_format,
            }
            if view_id:
                params["viewId"] = view_id
                if ignore_view_query:
                    params["ignoreViewQuery"] = True
            if projection:
                params["projection"] = list(projection)
            if filter_obj:
                params["filter"] = filter_obj
            if use_cursor and cursor:
                params["cursor"] = cursor
            elif skip > 0:
                params["skip"] = skip

            resp = self.request("GET", "/table/%s/record" % table_id, params=params)
            batch = resp.get("records", [])
            if not batch:
                break
            records.extend(batch)

            if len(batch) < take:
                break

            next_cursor = resp.get("nextCursor") or (resp.get("extra") or {}).get("nextCursor")
            if use_cursor and next_cursor:
                cursor = next_cursor
            elif use_cursor and cursor:
                # Server returned cursors earlier and omitted nextCursor on the final exact-size page.
                break
            else:
                skip += len(batch)

        return records

    # ------------------------------------------------------------------
    # Write / Delete records with batching & circuit breaker
    # ------------------------------------------------------------------
    def create_records(
        self,
        table_id,
        records_fields,
        field_key_type="name",
        typecast=True,
        batch_size=DEFAULT_BATCH_WRITE_SIZE,
        sanitize=True,
    ):
        """
        Batch POST /api/table/{tableId}/record.
        Returns summary dict with created_ids, failed_batches, circuit_broken.
        """
        size = max(1, min(int(batch_size), 200))
        created_ids = []
        failed_batches = []
        consecutive_failures = 0
        circuit_broken = False

        for start in range(0, len(records_fields), size):
            chunk = records_fields[start : start + size]
            payload_rows = []
            for row in chunk:
                fields = sanitize_fields(row) if sanitize else dict(row)
                payload_rows.append({"fields": fields})
            body = {
                "fieldKeyType": field_key_type,
                "typecast": bool(typecast),
                "records": payload_rows,
            }
            try:
                resp = self.request("POST", "/table/%s/record" % table_id, json_body=body)
                for rec in resp.get("records", []):
                    if rec.get("id"):
                        created_ids.append(rec["id"])
                consecutive_failures = 0
            except TeableAPIError as exc:
                consecutive_failures += 1
                failed_batches.append({"offset": start, "count": len(chunk), "error": str(exc)})
                if consecutive_failures >= self.circuit_breaker_threshold:
                    circuit_broken = True
                    break

        return {
            "created_ids": created_ids,
            "failed_batches": failed_batches,
            "circuit_broken": circuit_broken,
        }

    def update_records(
        self,
        table_id,
        id_and_fields_list,
        field_key_type="name",
        typecast=True,
        batch_size=DEFAULT_BATCH_WRITE_SIZE,
        sanitize=True,
    ):
        """
        Batch PATCH /api/table/{tableId}/record.
        `id_and_fields_list`: list of {"id": "rec...", "fields": {...}}.
        """
        size = max(1, min(int(batch_size), 200))
        updated_ids = []
        failed_batches = []
        consecutive_failures = 0
        circuit_broken = False

        for start in range(0, len(id_and_fields_list), size):
            chunk = id_and_fields_list[start : start + size]
            payload_rows = []
            for item in chunk:
                fields = sanitize_fields(item["fields"]) if sanitize else dict(item["fields"])
                payload_rows.append({"id": item["id"], "fields": fields})
            body = {
                "fieldKeyType": field_key_type,
                "typecast": bool(typecast),
                "records": payload_rows,
            }
            try:
                self.request("PATCH", "/table/%s/record" % table_id, json_body=body)
                updated_ids.extend([item["id"] for item in chunk])
                consecutive_failures = 0
            except TeableAPIError as exc:
                consecutive_failures += 1
                failed_batches.append({"offset": start, "count": len(chunk), "error": str(exc)})
                if consecutive_failures >= self.circuit_breaker_threshold:
                    circuit_broken = True
                    break

        return {
            "updated_ids": updated_ids,
            "failed_batches": failed_batches,
            "circuit_broken": circuit_broken,
        }

    def update_record(self, table_id, record_id, fields, field_key_type="name", typecast=True, sanitize=True):
        """Single-row PATCH /api/table/{tableId}/record/{recordId}."""
        clean = sanitize_fields(fields) if sanitize else dict(fields)
        body = {
            "fieldKeyType": field_key_type,
            "typecast": bool(typecast),
            "record": {"fields": clean},
        }
        return self.request("PATCH", "/table/%s/record/%s" % (table_id, record_id), json_body=body)

    def delete_records(self, table_id, record_ids, batch_size=DEFAULT_BATCH_DELETE_SIZE):
        """
        Safe batch DELETE /api/table/{tableId}/record?recordIds[]=...
        Clamps batch_size to [1, 200] (recommended 100) to avoid HTTP 414 URI
        Too Long and backend trash/memory spikes, with circuit breaker protection.
        """
        size = max(1, min(int(batch_size), 200))
        deleted_ids = []
        failed_batches = []
        consecutive_failures = 0
        circuit_broken = False

        for start in range(0, len(record_ids), size):
            chunk = record_ids[start : start + size]
            try:
                self.request(
                    "DELETE",
                    "/table/%s/record" % table_id,
                    params={"recordIds": chunk},
                )
                deleted_ids.extend(chunk)
                consecutive_failures = 0
            except TeableAPIError as exc:
                consecutive_failures += 1
                failed_batches.append({"offset": start, "count": len(chunk), "error": str(exc)})
                if consecutive_failures >= self.circuit_breaker_threshold:
                    circuit_broken = True
                    break

        return {
            "deleted_ids": deleted_ids,
            "failed_batches": failed_batches,
            "circuit_broken": circuit_broken,
        }

    # ------------------------------------------------------------------
    # Attachment upload (direct record cell upload)
    # ------------------------------------------------------------------
    def upload_attachment_to_record(self, table_id, record_id, field_id, file_path, content_type=None):
        """
        POST /api/table/{tableId}/record/{recordId}/{fieldId}/uploadAttachment
        Appends a local file to an attachment cell on an existing record.
        """
        filename = os.path.basename(file_path)
        with open(file_path, "rb") as fh:
            data = fh.read()
        mime = content_type or "application/octet-stream"
        body, content_type_hdr = _build_multipart_body("file", filename, data, content_type=mime)
        return self.request(
            "POST",
            "/table/%s/record/%s/%s/uploadAttachment" % (table_id, record_id, field_id),
            raw_body=body,
            extra_headers={"Content-Type": content_type_hdr},
        )
