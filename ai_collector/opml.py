import re
import xml.etree.ElementTree as ET
from urllib.parse import urlparse
from .normalize import stable_id

FEED_URL_OVERRIDES = {
    # GenAI Brief 里的 tag feed 返回空频道，官方 AI 博客 Feed 正常更新
    "https://blogs.cisco.com/tag/ai/feed": "https://blogs.cisco.com/ai/feed",
}

# 实测持续返回 403/429/503（非临时抖动），导入时默认关闭并在 notes 说明原因
KNOWN_BLOCKED_FEEDS = {
    "https://www.sap.com/news/feed": "Returns 403 Forbidden (nginx blocks automated clients; news.sap.com also 403).",
    "https://venturebeat.com/category/ai/feed/": "Returns 429 Vercel Security Check from this network; disabled until accessible.",
    "https://www.nature.com/natmachintell.rss": "Returns 503 Varnish 'Backend is unhealthy' persistently.",
    "https://www.globenewswire.com/RssFeed/keyword/artificial%20intelligence": "Returns 403 Akamai Access Denied.",
    "https://www.globenewswire.com/RssFeed/industry/9535-Software/feedTitle/GlobeNewswire%20-%20Industry%20News%20on%20Software": "Returns 403 Akamai Access Denied.",
}

def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")

def parse_opml(content: bytes | str) -> list[dict]:
    root = ET.fromstring(content)
    body = root.find("body")
    nodes = list(body) if body is not None else list(root)
    rows = []
    for top in nodes:
        if top.attrib.get("xmlUrl") or top.attrib.get("xmlurl"):
            group = ""
            entries = [top]
        else:
            group = top.attrib.get("text") or top.attrib.get("title") or ""
            entries = [
                n for n in top.iter("outline")
                if n is not top and (n.attrib.get("xmlUrl") or n.attrib.get("xmlurl"))
            ]
        for node in entries:
            raw_url = node.attrib.get("xmlUrl") or node.attrib.get("xmlurl")
            if not raw_url:
                continue
            feed_url = FEED_URL_OVERRIDES.get(raw_url, raw_url)
            title = node.attrib.get("title") or node.attrib.get("text") or urlparse(feed_url).netloc
            category = (node.attrib.get("category") or "news").lower().replace(" ", "_")[:100]
            group_slug = _slug(group)
            subcategory = f"genai_brief_{group_slug}"[:100] if group_slug else "genai_brief"
            source_id = "opml_" + stable_id("opml", feed_url, title)[:16]
            row = {
                "source_id": source_id,
                "source_name": title[:300],
                "category": category,
                "subcategory": subcategory,
                "fetch_method": "rss",
                "enabled": feed_url not in KNOWN_BLOCKED_FEEDS,
                "priority": 2,
                "update_interval": 1800,
                "feed_url": feed_url,
                "source_url": node.attrib.get("htmlUrl"),
                "params": {}
            }
            if feed_url in KNOWN_BLOCKED_FEEDS:
                row["notes"] = KNOWN_BLOCKED_FEEDS[feed_url]
            rows.append(row)
    return rows

def import_opml_to_yaml(content: bytes | str, output_path, merge=True):
    from pathlib import Path
    import yaml
    path = Path(output_path)
    existing = []
    if merge and path.exists():
        existing = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("sources", [])
    new = parse_opml(content)
    by_id = {x["source_id"]: x for x in existing}
    for item in new:
        prev = by_id.get(item["source_id"])
        if prev is not None:
            for key in ("enabled", "notes"):
                if key in prev:
                    item[key] = prev[key]
        by_id[item["source_id"]] = item
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"sources": list(by_id.values())}, allow_unicode=True, sort_keys=False),
                    encoding="utf-8")
    return len(new)
