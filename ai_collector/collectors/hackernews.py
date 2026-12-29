import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import requests
from .base import BaseCollector
from ..normalize import parse_datetime, clean_text

DEFAULT_AI_PATTERN = (
    r"(\bAI\b|\bA\.I\.\b|\bLLMs?\b|GPT|OpenAI|Anthropic|Claude|Gemini|DeepSeek|Llama|Mistral|Qwen|"
    r"machine learning|deep learning|neural|\bagents?\b|agentic|transformer|diffusion|inference|"
    r"fine[- ]?tun|RAG\b|prompt|model weights|open weights)"
)

class HackerNewsCollector(BaseCollector):
    def fetch(self):
        api = self.params.get("api", "algolia")
        if api == "firebase":
            return self._fetch_firebase()
        if api == "algolia":
            return self._fetch_algolia()
        raise ValueError(f"Unsupported Hacker News api: {api}")

    def _fetch_algolia(self):
        query = self.params.get("query", "AI OR LLM OR agent")
        limit = min(int(self.params.get("max_items", 50)), 100)
        search = self.get("https://hn.algolia.com/api/v1/search", params={
            "query": query,
            "tags": "story",
            "hitsPerPage": limit,
            "advancedSyntax": "true",
        }).json()
        items = []
        for hit in search.get("hits", []):
            url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
            items.append({
                "title": clean_text(hit.get("title")) or "(untitled)",
                "url": url,
                "content": clean_text(hit.get("story_text")),
                "author": hit.get("author"),
                "published_at": parse_datetime(hit.get("created_at")),
                "tags": ["hackernews"],
                "raw_data": {"hn_id": hit.get("objectID"), "points": hit.get("points"),
                             "num_comments": hit.get("num_comments"), "via": "algolia"}
            })
        return items

    def _fetch_firebase(self):
        story_type = self.params.get("story_type", "topstories")
        if story_type not in ("topstories", "beststories", "newstories"):
            raise ValueError(f"Unsupported Hacker News story_type: {story_type}")
        scan_limit = min(int(self.params.get("scan_limit", 200)), 500)
        max_items = min(int(self.params.get("max_items", 50)), 200)
        base = self.params.get("firebase_base", "https://hacker-news.firebaseio.com/v0").rstrip("/")
        ua = self.session.headers.get("User-Agent", "AIIntelligenceCollector/0.1")

        ids = self.get(f"{base}/{story_type}.json").json()[:scan_limit]

        def get_item(item_id):
            try:
                r = requests.get(f"{base}/item/{item_id}.json", headers={"User-Agent": ua}, timeout=15)
                return r.json() if r.status_code == 200 else None
            except Exception:
                return None

        with ThreadPoolExecutor(max_workers=min(int(self.params.get("workers", 16)), 32)) as pool:
            stories = list(pool.map(get_item, ids))

        pattern = self.params.get("keyword_regex")
        if pattern is None and self.params.get("ai_filter", True):
            pattern = DEFAULT_AI_PATTERN
        regex = re.compile(pattern, re.I) if pattern else None

        items = []
        for s in stories:
            if not s or s.get("type") != "story" or s.get("deleted") or s.get("dead"):
                continue
            haystack = f"{s.get('title') or ''} {s.get('text') or ''}"
            if regex and not regex.search(haystack):
                continue
            hn_url = f"https://news.ycombinator.com/item?id={s.get('id')}"
            ts = s.get("time")
            items.append({
                "title": clean_text(s.get("title")) or "(untitled)",
                "url": s.get("url") or hn_url,
                "content": clean_text(s.get("text")),
                "author": s.get("by"),
                "published_at": datetime.fromtimestamp(ts, tz=timezone.utc) if ts else None,
                "tags": ["hackernews", f"points:{s.get('score', 0)}"],
                "raw_data": {
                    "hn_id": str(s.get("id")),
                    "points": s.get("score"),
                    "num_comments": s.get("descendants"),
                    "hn_url": hn_url,
                    "via": f"firebase_{story_type}",
                },
            })
            if len(items) >= max_items:
                break
        return items
