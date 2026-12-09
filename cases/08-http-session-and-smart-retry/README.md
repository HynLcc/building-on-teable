# Case 08: HTTP Connection Reuse & Smart Retry Matrix

> **English** · [中文说明](#中文说明)

## Why Blind Retries Break Production (Any Language)

1. **Retrying `400`/`401`/`403`/`404` is pointless**: client/permission/schema errors will never succeed on retry.
2. **Retrying a `POST` timeout duplicates data**: the server may have already inserted the batch before the response timed out; retrying `POST` creates 2x–3x duplicate records.

## Smart Retry Matrix

- **Reuse HTTP connections / Keep-Alive pools** across batches (e.g., shared `http.Agent`/`fetch` in JS/TS, `requests.Session()` in Python, `http.Client` in Go).
- **Retry with exponential backoff** (respecting `Retry-After`): `429`, `500`, `502`, `503`, `504`, connection errors, and **idempotent** (`GET`/`PATCH`/`DELETE`) timeouts.
- **Never auto-retry**: `4xx` (except `429`) and **`POST` timeouts**.

## Run Offline Demo

```bash
python3 cases/08-http-session-and-smart-retry/run.py
```

---

## 中文说明

- **核心要点**：跨批次复用 HTTP 连接池；只对 `429/5xx`、建连异常和幂等请求（`GET`/`PATCH`/`DELETE`）超时退避重试；**严禁重试 `4xx`（除 `429`）与 `POST` 超时**（避免整批记录双倍重复写入）。
