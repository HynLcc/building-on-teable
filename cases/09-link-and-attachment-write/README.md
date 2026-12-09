# Case 09：关联字段（Link）写入与附件上传标准流程

## 适用场景

需要写入跨表关联列（例如把巡检记录关联到某台设备），以及把本地生成的 PDF / 图片 / Excel 报告上传到某条记录的附件列。

## 核心要点

1. **关联字段（Link）写入**：
   - 最稳妥的方式是先查出目标表对应记录的 `recId`，写入 `{"id": "recXXXX"}`（多关联传数组 `[{"id": "rec1"}, {"id": "rec2"}]`）；
   - 开启 `typecast: true` 时也支持按主列显示文本（`title`）自动匹配，但在存在重名记录时优先用 `recId`。
2. **附件字段写入**：
   - 先 `POST` 或定位已有记录拿到 `recordId`，再调用：
     `POST /api/table/{tableId}/record/{recordId}/{fieldId}/uploadAttachment`（`multipart/form-data`，表单字段名 `file`），接口会自动把附件追加到该单元格。

## 运行方式

```bash
python3 cases/09-link-and-attachment-write/run.py
```
