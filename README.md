# Teable API Cookbook（客户与 AI Agent 实战最佳实践）

> 面向 **企业客户开发 / RPA 工程师** 与 **AI Coding Agent** 的 Teable 接口最佳实践与可运行小案例库。  
> 全部案例兼容 **Python 3.7+**（可直接参考用于来也 RPA / UiBot 6.0 等内置老版本 Python 的环境），内置本地 Mock 服务端，**不用配 Token 就能一键离线跑通并直观看到“错误写法 vs 正确写法”的指标对比**。

---

## 为什么整理这个仓库？

生产中绝大多数“系统卡顿、加载几十秒、磁盘/回收站爆满、404/414 报错、数据翻倍或误清空”，都不是平台上限问题，而是**调用方式太暴力**或**AI 生成代码踩了典型坑**：

- **写入侧暴力调用（RPA / 定时同步）**：每轮“先全表删除再全量写入”、重复键整组删插、循环上限写错导致死循环删数、空数据源误清线上表、`POST` 超时盲目重试导致双倍写入 → 撑爆 `table_trash` / `record_trash` 与数据库 WAL 归档。
- **读取侧慢应用模式（AI 生成 App / 看板）**：服务端单次查询只需 25~50ms，应用却因为“单队列串行 + 固定 sleep、每读一表重复鉴权、首屏把 100 列宽表和归档表整表拉下来前端筛选、改一行重刷整表”，把首屏硬生生拖成 **10~120 秒**（按最佳实践改造后可降至 **1~2 秒**）。

---

## 场景选型矩阵（9 个可运行小 Case）

| 场景 | 典型痛点 | 正确做法 | 实战 Case |
| --- | --- | --- | --- |
| **Web 应用 / 内部 ERP / 看板首屏加载** | AI 写的代码把几十毫秒接口拖成几十秒首屏 | 有限并发（~6）+ 缓存共享配置/鉴权 + 服务端分页筛选 + `projection` 只读屏幕列 + 按需加载弹窗/详情 + 保存后只刷变更行 | [01-app-fast-loading](cases/01-app-fast-loading/) |
| **大表读取与按条件导出** | 一次拉全表全列超慢，或深分页越翻越慢 | `take<=1000` + `cursor` 游标翻页 + `projection` 减负 + 服务端 `filter` / `viewId` | [02-read-pagination-and-projection](cases/02-read-pagination-and-projection/) |
| **有唯一键的数据同步（台账/订单/明细）** | 每次全删重插丢 `recId`、日期时区不对齐导致假差异 | 差量同步：**新增 → 原地 `PATCH` → 删除**；日期/空白/关联对象归一化 + 空源保护 | [03-diff-sync-by-unique-key](cases/03-diff-sync-by-unique-key/) |
| **无主键表 / 重复唯一键的 RPA 定时同步** | 全表清空或重复键整组删插导致回收站与磁盘爆炸 | 无主键用 `_row_hash` 多重集差量同步；重复键用**最小差异原地 `PATCH`**（0 回收站膨胀） | [04-rpa-no-pk-and-dup-key-sync](cases/04-rpa-no-pk-and-dup-key-sync/) |
| **单行汇总 / 看板状态卡刷新** | 只有 1 行却每次删了重写，持续产生垃圾快照 | 永远只对已有行做**原地 `PATCH`**（值没变则 0 请求） | [05-single-row-summary-update](cases/05-single-row-summary-update/) |
| **大批量历史数据清理** | 单次删 >200 条报 HTTP 414，或失败死循环 | 单批 **100 条** + 固定上限 + **连续 3 批失败熔断** | [06-safe-batch-delete-and-breaker](cases/06-safe-batch-delete-and-breaker/) |
| **业务表经常加减列 / 含公式列 / Excel 脏值** | 表结构一改就 404，或写计算列 / `NaN` / 空串报错 | 写前 `GET /field` 预检过滤未知列与 `isComputed`（403 自动降级）+ 清洗 `""`/`NaN` | [07-metadata-preflight-and-sanitize](cases/07-metadata-preflight-and-sanitize/) |
| **弱网 / 偶发 429 / 502 下的高可靠调用** | 重试 `POST` 超时导致双倍脏数据，或反复重试 400 | 复用 `requests.Session()` + 只重试 429/5xx 与幂等超时（**严禁重试 4xx 和 `POST` 超时**） | [08-http-session-and-smart-retry](cases/08-http-session-and-smart-retry/) |
| **写入关联表字段（Link）与上传附件** | 关联列不知道传啥格式，附件传不上去 | 关联列按 `id`/`title` 写入；附件走 `uploadAttachment` 标准上传 | [09-link-and-attachment-write](cases/09-link-and-attachment-write/) |

---

## 一分钟离线试跑（无需 Token）

```bash
git clone https://github.com/HynLcc/teable-api-cookbook.git
cd teable-api-cookbook

# Case 01：对比「AI 慢应用写法」vs「优化读法」的首屏耗时与请求数
python3 cases/01-app-fast-loading/run.py

# Case 04：对比「RPA 暴力全删全插」vs「差量同步」连续 20 轮的回收站膨胀差异
python3 cases/04-rpa-no-pk-and-dup-key-sync/run.py

# 一次性跑完所有 Case 的自动化校验
python3 -m unittest discover -s tests -v
```

> 如需在**真实 Teable 测试表**上体验 `02-read-pagination-and-projection`，设置环境变量后加 `--live` 即可：
> ```bash
> export TEABLE_BASE_URL="https://app.teable.ai"
> export TEABLE_TOKEN="teable_pat_xxx"
> export TEABLE_TABLE_ID="tblXXXXXXXXXXXXXX"
> python3 cases/02-read-pagination-and-projection/run.py --live
> ```

---

## 核心文档

- [`AGENTS.md`](AGENTS.md)：给 AI Agent 直接读取的精简规范（写 Teable 应用与同步脚本前必查清单）。
- [`docs/SOP.md`](docs/SOP.md)：可直接发给企业客户 / RPA 团队的《Teable 接口与 RPA 接入最佳实践 SOP》。
- [`lib/`](lib/)：可直接复用的 Python 3.7+ 参考客户端（`teable_client.py`）、差量同步引擎（`sync_engine.py`）和本地 Mock 服务端（`mock_server.py`）。

## License

[MIT](LICENSE)
