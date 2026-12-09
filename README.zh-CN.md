# Building on Teable（基于 Teable 的业务开发与实践手册）

[English](README.md) | **简体中文** | [在线浏览站点](https://app1rqkgcqbt0pxvojm.teable.app)

面向 **业务开发者、RPA/集成工程师与 AI Coding Agent** 的跨语言 Teable 开发与集成最佳实践。  
采用**渐进式披露**结构：先扫一眼核心认知与索引表，按遇到的场景只点开对应的 Case。

## 四条底层认知（与编程语言无关）

无论使用 JS/TS、Python、Go、Java 还是 RPA，绝大多数生产故障都源于把**协作型多维表格**当成了普通临时表：

1. **每行都有持久身份（`recId`）**：关联关系、评论与人工维护列都挂在上面；应差量原地更新，不要删了重建。
2. **每次 `DELETE` 都有真实存储代价**：删除会写入回收站快照并放大数据库 WAL 归档；数据无变化时必须做到 0 写 0 删。
3. **宽表极忌无脑全量拉取**：只读屏幕需要的数据（服务端分页、筛选与 `projection[]`），绝不用串行 `sleep` 队列拖慢独立读请求。
4. **写操作并非都幂等**：同步必须遵循 `Create → Update → Delete`，做好空源保护，严禁盲目重试 `POST` 超时。

## 问题案例索引（按需展开）

| 线上症状 / 业务场景 | 抽象出的核心问题 | 对应案例 |
| --- | --- | --- |
| 数据不大、接口仅几十毫秒，应用首屏却要 10–120 秒 | 串行硬 sleep 队列、重复鉴权、宽表与归档表全量盲拉、改一行整表重刷 | [01 · 应用首屏加载极慢](cases/zh-CN/01-slow-app-initial-load.md) |
| 定时同步越跑越慢、回收站与磁盘爆炸、手工列与 `recId` 丢失 | 全表先删后插、重复键整组重建、单行汇总删旧插新 | [02 · 同步致回收站与磁盘膨胀](cases/zh-CN/02-trash-and-disk-bloat-on-sync.md) |
| 同步写一半把线上表删空，或数据莫名其妙翻倍 | 先删后增、空数据源清空整表、`POST` 超时盲目重试、死循环删数 | [03 · 同步误清空与数据翻倍](cases/zh-CN/03-sync-data-loss-and-duplicates.md) |
| 表改个列就报 `404`/`400`，或数据没变却每轮全量重写 | 表结构漂移、误写计算列、空串/`NaN` 脏值、日期时区与格式假差异 | [04 · 字段变更报错与脏数据写入](cases/zh-CN/04-schema-drift-and-dirty-writes.md) |
| 大表翻页慢、批量删报 `414`、关联列和附件不知怎么写 | 缺 `cursor`/`projection[]`、单批删除超 URL 上限、Link/附件格式不对 | [05 · 大表查询、批次上限与富字段写入](cases/zh-CN/05-large-table-query-and-writes.md) |

## 给 AI Agent 使用

直接把 [`AGENTS.md`](AGENTS.md) 加入 Agent 上下文——它只放精炼红线，并按任务路由到具体 Case，避免一次性塞爆上下文。

## License

[MIT](LICENSE)
