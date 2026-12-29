# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

配置驱动的 AI 情报采集器（Python 3.10+，SQLAlchemy 2.0）：从 YAML 读取来源定义，经各平台 Collector 抓取、URL 规范化与跨源去重后写入 SQLite（默认）或 PostgreSQL，支持单次并发采集、定时轮询与 OPML 导入。

## 常用命令

所有命令默认在仓库根目录执行：CLI 的 `--config` 默认值（`config/sources.yaml`）和默认 SQLite 路径（`./data/ai_intelligence.db`）按当前工作目录（CWD）相对解析（`load_sources(None)` 在显式调用时回退到 `ROOT/config/sources.yaml`）。

```bash
pip install -r requirements.txt
pip install -e .          # 可选，提供 ai-collector 命令名

# 离线测试：独立顶层 assert 脚本（不是 pytest 用例），内部在导入 db 前把 DATABASE_URL 指到临时目录
python smoke_test.py

# 端到端来源体检：真实抓取并写库；任一启用源报错或返回 0 条则退出码 1
python -m ai_collector.cli check
python -m ai_collector.cli --config config/sources.opml.yaml check --workers 16

# PostgreSQL 可选：docker compose up -d postgres
```

仓库未配置 pytest、ruff、black、flake8。

### CLI 规则

- 运行方式：`python -m ai_collector.cli <子命令>` 或 `ai-collector <子命令>`（需 `pip install -e .`）。`cli.py` 已有 `if __name__ == "__main__": sys.exit(main())`。
- **`--config` 定义在顶层 parser 上，必须放在子命令之前**：`python -m ai_collector.cli --config config/sources.opml.yaml check`。
- 子命令：`init`、`fetch`、`check`、`run`、`sources`、`latest [--limit N]`、`import-opml [--url ... --output ...]`。
- `fetch` / `check` 参数：`--source <source_id>`（可重复；指定后即使 `enabled: false` 也会抓取）、`--workers`（默认 8）；`fetch` 另有 `--strict`（有源失败或返回 0 条时退出码为 1，不加 `--strict` 时退出码恒为 0）。

### 环境变量与配置加载

- **`.env` 会自动加载**：`ai_collector/config.py` 导入时执行 `_load_dotenv()`（查找 `CWD/.env` 然后 `ROOT/.env`），使用 `os.environ.setdefault`，已存在的环境变量优先。
- `db.py` 在模块 import 时就读取 `DATABASE_URL` 并创建全局 `engine`，进程启动后再改 `DATABASE_URL` 无效；测试隔离必须在 `import ai_collector.db` 之前设置（参考 `smoke_test.py`）。SQLite 引擎已设 `check_same_thread=False` 和 `timeout=30`。
- `GITHUB_TOKEN`（可选）、`GITLAB_TOKEN`（可选）、`PRODUCT_HUNT_TOKEN`（可选，不设时走官方 Atom Feed）、`REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET` / `REDDIT_USER_AGENT`（Reddit OAuth）。

## 架构与关键机制

### 数据流与 CLI 副作用

`load_sources()`（补默认值 `enabled=True`、`priority=3`、`update_interval=3600`、`params={}`）
→ `sync_sources()`（按 `source_id` upsert 到 `sources` 表）
→ `service.fetch_source(cfg)`（按 `cfg["fetch_method"]` 查 `collectors.COLLECTORS` 调 `.fetch()`）
→ 跳过缺 `title`/`url` 的行（计 `skipped`）→ `canonicalize_url(url)` → 先查批次内 `batch_items` 字典、再查 DB → 插入或更新 → 提交并回写 `sources` 状态。

`cli.py` 在分发子命令前几乎总会执行 `init_db()` 和 `sync_sources()`：

- 只读命令 `sources`、`latest` 也会建库并同步来源表（唯一例外：`import-opml` 且 `--config` 文件不存在时以空列表同步，方便首次导入到全新路径）。
- YAML 每次运行会覆盖 DB 中的 `enabled`、`priority` 等字段；从 YAML 删除来源不会删除 DB 旧行（但 `fetch`/`check`/`run` 只遍历 YAML 列表）。
- `sources` 子命令只展示当前 YAML 中列出的 `source_id`（不再像早期版本那样把 DB 里残留的旧来源一起打印）。

### 并发与批内去重

- `fetch_all(..., workers=8)` 用 `ThreadPoolExecutor` 并发调用 `fetch_source`。`service.py` 用模块级 `_DB_WRITE_LOCK`（`threading.Lock`）把 SQLite/DB 的写事务串行化，网络请求仍在锁外并发。
- **`batch_items` 不能省**：`SessionLocal` 设了 `autoflush=False`，单批数据里若有多条规范化后 `canonical_url` 相同的记录（OpenAI Feed 实测出现过），只查 DB 会重复 INSERT 触发 `uq_content_canonical_url` 冲突；必须同时查 `batch_items`。

### 去重与归属语义

- `canonicalize_url` 小写 scheme/netloc、去 fragment、去末尾 `/`（根路径保留 `/`）、剔除 `utm_*`/`fbclid`/`gclid`，不排序剩余 query。
- 跨源同一 `canonical_url` 保留首次来源归属（`source_id`、`source_name`、`item_id`、`url`、`collected_at`、`author` 不改），只刷新非 `None` 的 `title`、`content`、`published_at`、`tags`、`raw_data`。`batch_items` 内的同批后续重复行同理（保留首次的归属字段，更新可变字段）。

### 各 Collector 要点与外部站点现状（2026-12-29 实测）

- `huggingface`（`params.kind`）：`papers` 走 `/api/daily_papers`；`trending` 用 BeautifulSoup 解析 `huggingface.co/papers/trending`（页面按桌面/移动渲染了两份 `h3`，按 paper_id 去重；无公开 `/api/papers/trending` JSON 接口）；`models`/`spaces` 走 Hub API（带 `full=true`）。
- Papers with Code（`paperswithcode.com` 及 `/api/v1/`）已 **302 全站跳转到 HF Trending Papers**，不要再按独立 API 抓。
- `github_trending` 解析 `https://github.com/trending`（robots.txt 未禁止 `/trending`，注意官方页面有时只有十几条卡片而非固定 25 条）；`github` 仍是 Search API。
- `gitlab` 支持 `params.queries` 多组查询合并去重。
- `hackernews`：`api: firebase` 拉 `topstories` 等 ID 列表并发抓详情再按关键词正则过滤（耗时可到 ~10s）；`api: algolia` 已传 `advancedSyntax=true`，支持 `OR`。
- `producthunt`：有 `PRODUCT_HUNT_TOKEN` 且未设 `prefer_feed` 时走 GraphQL；否则回退官方 `https://www.producthunt.com/feed?topic=...`（返回 200 Atom；注意 `/rss` 和首页 HTML 有 Cloudflare 403，只有 `/feed` 公开可用）。
- `reddit`：有 `REDDIT_CLIENT_ID`+`REDDIT_CLIENT_SECRET` 走 OAuth（`access_token` → `oauth.reddit.com`），否则尝试匿名 `.json` 再 `.rss`。**当前出口 IP 被 Reddit 网络策略封禁（403 `Blocked due to a network policy` / 429 / RSS 404）**，在 `sources.yaml` 里默认 `enabled: false`，并配了 `lobsters_ai`、`lobsters_ml` 作为默认启用的社区替代源。第三方归档站 PullPush 数据滞后数月、ArcticShift 不可用，不要拿它们冒充实时数据。
- There's An AI For That 页面、`/feed/`、`/api/` 均被 Cloudflare 403 拦截且 robots 禁抓 `/api/`：默认 `enabled: false`，启用的是替代源 `aixploria_ai_tools`（`https://www.aixploria.com/en/feed/`，更新频率约周级）。不要写绕过 Cloudflare 的逻辑。

### 新增来源或 Collector

- 普通 RSS/Atom：直接在 `config/sources.yaml` 加 `fetch_method: rss` 和 `feed_url`（可选 `params.limit`）。
- 新平台：继承 `BaseCollector`（自带 UA 的 `requests.Session`，30s 超时，`raise_for_status()`），实现 `fetch() -> list[dict]` 并在 `collectors/__init__.py` 的 `COLLECTORS` 注册。返回字段：`title`、`url`（必填）、`content`、`author`、`published_at`（用 `normalize.parse_datetime`，支持 Unix 秒时间戳、带 `tzinfos` 的常见时区缩写，返回 UTC aware datetime）、`tags`（list）、`raw_data`（可 JSON 序列化 dict）。

### 错误、OPML 与调度语义

- `fetch_source` 捕获所有异常写入 `sources.last_error`（截断 4000 字符）并在返回 JSON 里带 `error` 字段，本身不抛异常。自动化判断失败用 `check` 或 `fetch --strict` 的退出码，或解析 JSON。
- `import-opml` 默认输出到 **`config/sources.opml.yaml`**（不覆盖主配置），下载后合并（保留已有条目的 `enabled`/`notes`）并**立即执行 `sync_sources`**。`opml.py` 解析分组层级写入 `subcategory`（如 `genai_brief_companies_and_labs`），含 `FEED_URL_OVERRIDES`（Cisco 空 tag Feed → `https://blogs.cisco.com/ai/feed`）和 `KNOWN_BLOCKED_FEEDS`（5 个持续 403/429/503 的源导入时默认 `enabled: false` 并写 `notes`）。
- `run` 使用 APScheduler `BlockingScheduler(timezone="UTC")`，基于启动时的 `sources` 快照建 interval job（`update_interval` 秒，下限 60，`max_instances=1`，`coalesce=True`），不热加载 YAML。

## 项目边界与杂项

- 数据原则（README）：只抓公开 RSS/API/公开榜单页，不绕过登录、付费墙、Cloudflare 挑战、验证码或访问限制；遵守配额、robots.txt、条款与版权。遇到平台封锁优先用官方 OAuth/API 或说明并配置合规替代源。
- `ChatGPT-拆解博主流程-20261229-1745.md` 目前只有用户贴的 16 行信息源表格（原长文导出已被截断成该表格），是需求来源参考，不是代码或配置。
