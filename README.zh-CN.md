# Teable API Cookbook（客户与 AI Agent 实战最佳实践）

[English](README.md) | **简体中文**

> 面向 **企业客户开发、RPA 工程师与 AI Coding Agent** 的 Teable REST API 通用最佳实践与可运行小案例库（规范本身与编程语言无关，示例采用无依赖脚本实现）。  
> 内置本地 Mock 服务端，**不用配 Token 就能一键离线跑通并直观看到“错误写法 vs 正确写法”的指标对比**。

---

## 核心思想（与编程语言无关）

无论你用的是 **JS / TS、Python、Go、Java、RPA 还是 AI 自动生成的代码**，只要把**协作型多维表格**当成普通临时表来暴力操作，都会踩到一模一样的生产坑：

1. **每一行都有持久身份（`recId`）**：关联关系、评论以及业务人员手工维护的备注/审批列都挂在上面。定时同步绝不能“先全删再全插”，而应做差量比对并原地 `PATCH`。
2. **每一次 `DELETE` 都有真实存储代价**：删除会生成 `table_trash` / `record_trash` 快照并放大数据库 WAL 归档。数据无变化时必须做到 **0 新增、0 更新、0 删除**。
3. **多维宽表极忌无脑全量拉取**：业务表常有 50~120+ 列（含公式、长文本、附件）。应用读取必须把分页/筛选下推到服务端，用 `projection[]` 只拿可见列，缓存共享鉴权/配置，并用有限并发（~6）替代串行 `sleep()` 队列。
4. **写操作并非都幂等**：绝不自动重试 `POST` 超时；同步必须按 `Create → Update → Delete` 且写失败阻断删除；上游返回 0 行时默认保护不清空线上表。

本仓库 `cases/` 中的脚本只是为了让你一条命令就能跑出对比效果的轻量演示，**沉淀出来的思想与接口规范在 JS/TS、Python、Go、Java 与各类 RPA 中完全通用**。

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
| **弱网 / 偶发 429 / 502 下的高可靠调用** | 重试 `POST` 超时导致双倍脏数据，或反复重试 400 | 复用 HTTP 连接池 + 只重试 429/5xx 与幂等超时（**严禁重试 4xx 和 `POST` 超时**） | [08-http-session-and-smart-retry](cases/08-http-session-and-smart-retry/) |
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
- [`docs/SOP.zh-CN.md`](docs/SOP.zh-CN.md)（[English](docs/SOP.md)）：可直接发给企业客户 / RPA 团队的《Teable 接口与 RPA 接入最佳实践 SOP》。
- [`lib/`](lib/)：可直接复用的参考客户端（`teable_client.py`）、差量同步引擎（`sync_engine.py`）和本地 Mock 服务端（`mock_server.py`）。

## License

[MIT](LICENSE)
