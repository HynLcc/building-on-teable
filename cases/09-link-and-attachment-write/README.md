# Case 09: Link Fields & Local Attachment Uploads

> **English** · [中文说明](#中文说明)

## Key Practices

1. **Writing Link fields**: look up the target record's `recId` first and write `{"id": "recXXXX"}` (or `[{"id": "rec1"}, {"id": "rec2"}]` for multi-link). With `typecast: true`, primary-field text matching also works, but `recId` avoids ambiguity on duplicate titles.
2. **Uploading attachments**: create or locate the target record first to get `recordId`, then send `multipart/form-data` (field name `file`) to:
   `POST /api/table/{tableId}/record/{recordId}/{fieldId}/uploadAttachment`

## Run Offline Demo

```bash
python3 cases/09-link-and-attachment-write/run.py
```

---

## 中文说明

- **核心要点**：关联字段（Link）优先查目标表 `recId` 按 `{"id": "recXXXX"}` 写入；附件先建行拿到 `recordId`，再通过 `POST /api/table/{tableId}/record/{recordId}/{fieldId}/uploadAttachment` 追加上传。
