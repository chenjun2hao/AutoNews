# AI Intelligence Collector

配置驱动的 AI 信息源采集器：采集论文、开源项目、AI 产品、技术社区与行业资讯，统一标准化、按 `canonical_url` 去重后写入 SQLite（默认）或 PostgreSQL。

## 1. 支持的采集方式（`fetch_method`）

| `fetch_method` | 说明 | 常用 `params` |
|---|---|---|
| `rss` | 任意 RSS / Atom Feed（含 Reddit RSS 回退、OPML 单源） | `limit`（可选，限制条数）；`feed_url` 写在来源顶层 |
| `arxiv` | arXiv Atom API | `search_query`、`max_results`（上限 200） |
| `huggingface` | HF Daily Papers / Trending Papers / Hub Models / Spaces | `kind`: `papers`（默认）、`trending`（Trending 论文页）、`models`、`spaces`；`limit`、`sort`、`search`、`filter`、`endpoint` |
| `github` | GitHub Search Repositories API | `query`、`sort`、`order`、`per_page`；支持环境变量 `GITHUB_TOKEN` |
| `github_trending` | GitHub Trending 官方页面解析（非第三方 RSS） | `since`（`daily`/`weekly`/`monthly`）、`language`（可选，如 `python`） |
| `gitlab` | GitLab Projects API（免 Token 可调） | `queries`（多个查询字典列表，结果自动合并去重）或 `search`/`topic`；`order_by`、`sort`、`per_page`；可选 `GITLAB_TOKEN` |
| `hackernews` | Hacker News Firebase API（按关键词过滤热榜）或 Algolia Search API | `api`: `firebase`（`story_type`、`scan_limit`、`max_items`、`keyword_regex`）或 `algolia`（`query`，已开启 `advancedSyntax`，支持 `OR`） |
| `producthunt` | 有 `PRODUCT_HUNT_TOKEN` 时走 GraphQL API；否则自动回退官方公开 Atom Feed | `topic`（默认 `artificial-intelligence`）、`first`、`prefer_feed`（true 时强制用 Feed） |
| `reddit` | Reddit OAuth API（有凭证时）或匿名 JSON / RSS | `subreddit`、`sort`（`hot`/`new`/`top`）、`limit`、`t` |

## 2. 环境要求与安装

- Python 3.10+
- 可选：Docker（用于 PostgreSQL）

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
# 如需使用 `ai-collector` 命令名，再执行：pip install -e .

cp .env.example .env             # Windows: Copy-Item .env.example .env
```

`.env` 会在 `ai_collector/config.py` 导入时自动加载（`setdefault` 语义：已 export 的环境变量优先，不会被 `.env` 覆盖）。

**环境变量（写入 `.env` 或提前 export）：**

- `DATABASE_URL`：默认 `sqlite:///./data/ai_intelligence.db`；PostgreSQL 示例见第 6 节。注意 `ai_collector/db.py` 在模块导入时读取一次该变量。
- `GITHUB_TOKEN`：可选，提高 GitHub Search 限额。
- `PRODUCT_HUNT_TOKEN`：可选，设置后 Product Hunt 走 GraphQL；不设置也能通过官方 Atom Feed 正常采集。
- `GITLAB_TOKEN`：可选，提高 GitLab API 限额。
- `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET` / `REDDIT_USER_AGENT`：Reddit OAuth（script 类型应用）凭证。当前出口 IP 被 Reddit 网络策略拦截（403 `network policy` / 429），需要有效凭证且网络未被拦截才能直连成功。
- `GENAI_BRIEF_OPML_URL`：`import-opml` 默认下载地址。

## 3. 日常使用与信息源体检

以下命令默认在仓库根目录执行。`--config` 是顶层参数，**必须放在子命令之前**。

```bash
# 初始化数据库并同步来源注册表
python -m ai_collector.cli init

# 逐源端到端体检：默认检查所有 enabled=true 的来源，并真实写库
# 有任何来源报错或返回 0 条时退出码为 1
python -m ai_collector.cli check

# 只检查指定来源（即使 YAML 中 enabled=false 也会检查）
python -m ai_collector.cli check --source reddit_machinelearning --source theres_an_ai_for_that

# 跑一轮采集（默认 8 并发；输出每个来源一行 JSON 统计）
python -m ai_collector.cli fetch
python -m ai_collector.cli fetch --strict                    # 任一源失败或 0 条则退出码 1
python -m ai_collector.cli fetch --source product_hunt_ai    # 只跑指定源

# 查看来源、最新内容、启动定时轮询（UTC）
python -m ai_collector.cli sources
python -m ai_collector.cli latest --limit 30
python -m ai_collector.cli run

# 离线单元/集成冒烟测试（使用临时 SQLite 库，不访问外网、不污染正式数据库）
python smoke_test.py
```

## 4. 信息源清单调试结果（2026-12-29 实测）

主配置在 [config/sources.yaml](config/sources.yaml)，默认启用的 **19 个来源全部通过 `check`**。对照目标信息源表格的落实情况：

| 序号 | 目标信息源 | 配置与实现方式 | 实测状态 |
|---|---|---|---|
| 1 | arXiv | `arxiv_ai`（`arxiv`） | 通过（100 条） |
| 2 | HF Papers | `huggingface_papers`（Daily Papers API） | 通过（100 条） |
| 3 | Papers with Code | `papers_with_code_trending`（`huggingface` `kind: trending`） | 通过（50 条）。**原站及 `/api/v1/` 已 302 跳转至 `https://huggingface.co/papers/trending`**，直接解析跳转目标 |
| 4 | GitHub Trending | `github_trending`（`github_trending`，官方页面） | 通过（当日榜单全部卡片，解析 star/fork/今日新增 star） |
| 5 | Hugging Face 开源 | `huggingface_hub_models`、`huggingface_hub_spaces` | 通过（50 / 30 条，按 `trendingScore` 排序） |
| 6 | GitLab Explore | `gitlab_ai_explore`（`gitlab`，合并 AI/LLM/ML 三个 topic 查询） | 通过（80+ 条，合并去重） |
| 7 | Product Hunt | `product_hunt_ai`（`producthunt`） | 通过（无 Token 走官方 `producthunt.com/feed?topic=...` Atom，30 条；有 Token 自动切 GraphQL） |
| 8 | There's An AI For That | 默认启用替代源 `aixploria_ai_tools`（AIxploria 官方 RSS）；直连项 `theres_an_ai_for_that` 默认 `enabled: false` | 替代源通过（10 条）。**TAAFT 页面、`/feed/`、`/api/` 均被 Cloudflare 403 挑战拦截，且 robots.txt 明确 `Disallow: /api/`**，故不绕过、不硬爬 |
| 9 | Hacker News | `hacker_news_ai`（Firebase `topstories` 过滤 AI 关键词）+ `hacker_news_search`（Algolia 搜索） | 均通过（约 45 / 50 条）。原配置 Algolia 未开 `advancedSyntax` 导致 `OR` 查询结果失真，已修复 |
| 10 | Reddit ML / LocalLLaMA | 默认启用社区替代源 `lobsters_ai`、`lobsters_ml`（Lobsters 官方 RSS）；`reddit_machinelearning`、`reddit_localllama` 已改用 `reddit` 采集器并默认 `enabled: false` | 替代源通过（各 25 条，当日新帖）。**当前出口 IP 被 Reddit 拦截**（匿名 JSON 403 `Blocked`、OAuth 未认证 403 `Blocked due to a network policy`、RSS 429/404），PullPush 数据滞后数月、ArcticShift 异常，故未采用归档站冒充实时数据。配置好 Reddit OAuth 凭证并在非拦截网络下可运行 `check --source reddit_machinelearning` 验证后开启 |
| 11 | GenAI Brief Sources | `genai_brief_aggregate`（聚合 RSS）默认启用；104 个单源通过 `import-opml` 导入到 `config/sources.opml.yaml` | 聚合源通过（100 条）。**OPML 启用单源 99 个全部通过 `check`**（5 个持续 403/429/503 的源默认关闭并写明原因） |
| 12 | TechCrunch AI | `techcrunch_ai` | 通过 |
| 13 | The Verge AI | `the_verge_ai`（官方 AI 分类 Atom） | 通过 |
| 14 | MarkTechPost | `marktechpost`（`params.limit: 30`） | 通过 |
| 15 | The Decoder | `the_decoder`（`https://the-decoder.com/feed/`） | 通过 |

### 单独使用 GenAI Brief OPML 单源配置

`config/sources.opml.yaml` 已生成并调好（保留 OPML 分组作为 `subcategory`，如 `genai_brief_companies_and_labs`；Cisco 空 Feed 已替换为官方 AI 博客 Feed `https://blogs.cisco.com/ai/feed`；SAP、VentureBeat、Nature MI、2 个 GlobeNewswire 共 5 个持续失败源已默认关闭并附 `notes`）。

```bash
python -m ai_collector.cli --config config/sources.opml.yaml check --workers 16
python -m ai_collector.cli --config config/sources.opml.yaml fetch
```

重新导入 OPML（默认写到独立的 `config/sources.opml.yaml`，**不会覆盖手写的 `config/sources.yaml`**，也不会丢主配置注释；合并时会保留已有条目的 `enabled` 和 `notes`）：

```bash
python -m ai_collector.cli import-opml
python -m ai_collector.cli import-opml --url "https://your-opml-url" --output config/custom.opml.yaml
```

## 5. 调度与并发行为

- `fetch` / `check` 默认 `--workers 8` 并发抓取。网络请求在线程池中并发执行，SQLite 写入通过进程内锁串行提交（已设置 `check_same_thread=False` 和 30s busy timeout）；同一批次内重复的规范化 URL 也会合并更新，不会触发唯一约束冲突。
- `run` 使用 APScheduler `BlockingScheduler(timezone="UTC")`，为每个启用源按 `update_interval`（下限 60 秒，`max_instances=1`、`coalesce=True`）建定时任务。配置在启动时读取，**改 YAML 或 `.env` 后需重启 `run`**。

## 6. PostgreSQL（可选）

```bash
docker compose up -d postgres    # 账号/密码 ai / ai_password，库 ai_intel
# 或在 .env / 环境变量中设置：
export DATABASE_URL="postgresql+psycopg://ai:ai_password@localhost:5432/ai_intel"
python -m ai_collector.cli init
python -m ai_collector.cli check
```

## 7. 数据模型与边界

- `sources`：来源注册与状态（`last_fetched_at`、`last_success_at`、`last_error`）。
- `content_items`：统一内容（`source_id`、`title`、`url`、`canonical_url`、`content`、`author`、`published_at`、`tags`、`raw_data` 等）。`canonical_url` 唯一约束去重；跨来源同一 URL 保留首次来源归属（`source_id`、`source_name`、`item_id`、`url`、`collected_at`、`author` 不改），只刷新非空的 `title`、`content`、`published_at`、`tags`、`raw_data`。
- 只采集公开 RSS/Atom、公开 API 与公开榜单页面，不绕过登录、付费墙、Cloudflare 挑战、验证码或访问限制；遵守 API 配额、robots.txt 与版权。
