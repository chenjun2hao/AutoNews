import os
import tempfile
from datetime import datetime, timezone

_tmp_dir = tempfile.mkdtemp(prefix="ai_collector_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_dir}/test.db"

from ai_collector.opml import parse_opml
from ai_collector.normalize import canonicalize_url, stable_id, parse_datetime
from ai_collector.collectors.github import parse_github_trending_html
from ai_collector.collectors.huggingface import parse_hf_trending_html
from ai_collector.collectors.producthunt import ProductHuntCollector
from ai_collector import service
from ai_collector.db import init_db, engine, SessionLocal
from ai_collector.models import ContentItem
from sqlalchemy import select

# 1. 原有基础断言
sample = """<?xml version="1.0"?><opml version="2.0"><body>
<outline text="Example" title="Example Feed" type="rss"
 xmlUrl="https://example.com/feed.xml" htmlUrl="https://example.com"/>
</body></opml>"""
feeds = parse_opml(sample)
assert len(feeds) == 1
assert feeds[0]["fetch_method"] == "rss"
assert canonicalize_url("https://EXAMPLE.com/post?utm_source=x&id=1#top") == "https://example.com/post?id=1"
assert len(stable_id("s", "https://example.com", "t")) == 64

# 2. 时间解析：Unix 时间戳与常见时区缩写
assert parse_datetime(1798507133) == datetime.fromtimestamp(1798507133, tz=timezone.utc)
est_dt = parse_datetime("2026-12-29 03:10:46 EST")
assert est_dt is not None and est_dt.tzinfo is not None
assert est_dt.astimezone(timezone.utc).hour == 8

# 3. OPML 分组与已知受限源处理
opml_grouped = """<?xml version="1.0"?><opml version="2.0"><body>
<outline text="Companies and labs">
  <outline title="Cisco" type="rss" xmlUrl="https://blogs.cisco.com/tag/ai/feed" htmlUrl="https://blogs.cisco.com/ai/"/>
</outline>
<outline text="Publications">
  <outline title="SAP" type="rss" xmlUrl="https://www.sap.com/news/feed"/>
</outline>
</body></opml>"""
g_rows = parse_opml(opml_grouped)
assert len(g_rows) == 2
assert g_rows[0]["feed_url"] == "https://blogs.cisco.com/ai/feed"
assert g_rows[0]["enabled"] is True
assert g_rows[0]["subcategory"] == "genai_brief_companies_and_labs"
assert g_rows[1]["enabled"] is False and g_rows[1]["notes"]

# 4. GitHub Trending 官方页解析
gh_html = """<article class="Box-row">
<h2><a href="/owner/repo">owner / repo</a></h2>
<p>Demo description</p>
<span itemprop="programmingLanguage">Python</span>
<a class="Link--muted">1,234</a><a class="Link--muted">56</a>
<span>789 stars today</span>
</article>"""
gh_items = parse_github_trending_html(gh_html)
assert len(gh_items) == 1
assert gh_items[0]["title"] == "owner/repo"
assert gh_items[0]["url"] == "https://github.com/owner/repo"
assert gh_items[0]["raw_data"]["stars"] == 1234
assert gh_items[0]["raw_data"]["forks"] == 56
assert gh_items[0]["raw_data"]["stars_daily"] == 789

# 5. HF Trending 页解析
hf_html = """<article>
<h3><a href="/papers/2612.12345">Paper Title</a></h3>
<p>Summary text</p>
<a href="/login">Upvote 42</a>
<span>Published on Dec 28, 2026</span>
<a href="https://github.com/org/repo">GitHub</a>
</article>"""
hf_items = parse_hf_trending_html(hf_html)
assert len(hf_items) == 1
assert hf_items[0]["url"] == "https://huggingface.co/papers/2612.12345"
assert hf_items[0]["raw_data"]["upvotes"] == 42
assert hf_items[0]["published_at"].day == 28

# 6. Product Hunt 无 Token 时回退官方 Atom Feed
class _FakeResp:
    content = b"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
    <entry><title>Tool X</title><link href="https://www.producthunt.com/products/x"/><id>tag:1</id>
    <published>2026-12-29T03:00:00-08:00</published>
    <summary>&lt;p&gt;Cool AI tool&lt;/p&gt;&lt;p&gt;&lt;a href="x"&gt;Discussion&lt;/a&gt; | &lt;a href="y"&gt;Link&lt;/a&gt;&lt;/p&gt;</summary>
    </entry></feed>"""

ph = ProductHuntCollector({"source_id": "ph_test", "fetch_method": "producthunt",
                          "params": {"topic": "artificial-intelligence", "first": 5}})
ph.get = lambda url, **kw: _FakeResp()
ph_items = ph.fetch()
assert len(ph_items) == 1
assert ph_items[0]["content"] == "Cool AI tool"
assert ph_items[0]["published_at"] is not None

# 7. 同一批次内 canonical_url 去重（防止 autoflush=False 下 UNIQUE 冲突）
cfg = {"source_id": "test_batch_src", "source_name": "Batch Test", "category": "news", "fetch_method": "dummy_test"}

class _DupCollector:
    def __init__(self, source):
        pass
    def fetch(self):
        return [
            {"title": "First", "url": "https://example.com/a?utm_source=x"},
            {"title": "Second", "url": "https://example.com/a"},
            {"title": "", "url": "https://example.com/missing-title"},
        ]

service.COLLECTORS["dummy_test"] = _DupCollector
try:
    init_db()
    service.sync_sources([cfg])
    r1 = service.fetch_source(cfg)
    assert r1["error"] is None and r1["inserted"] == 1 and r1["updated"] == 1 and r1["skipped"] == 1, r1
    r2 = service.fetch_source(cfg)
    assert r2["error"] is None and r2["inserted"] == 0 and r2["updated"] == 2 and r2["skipped"] == 1, r2
    with SessionLocal() as db:
        rows = db.scalars(select(ContentItem).where(ContentItem.canonical_url == "https://example.com/a")).all()
        assert len(rows) == 1
        assert rows[0].title == "Second"
finally:
    service.COLLECTORS.pop("dummy_test", None)
    engine.dispose()

print("Smoke test passed.")
