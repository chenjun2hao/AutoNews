import os
import re
from urllib.parse import urlencode
import feedparser
from .base import BaseCollector
from ..normalize import clean_text, parse_datetime

class ProductHuntCollector(BaseCollector):
    def fetch(self):
        token = os.getenv("PRODUCT_HUNT_TOKEN")
        if token and not self.params.get("prefer_feed", False):
            return self._fetch_graphql(token)
        return self._fetch_feed()

    def _fetch_graphql(self, token):
        query = """
        query($first: Int!) {
          posts(first: $first, order: VOTES) {
            edges { node { id name tagline url createdAt topics { edges { node { name } } } } }
          }
        }"""
        data = self.post("https://api.producthunt.com/v2/api/graphql",
                         headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                         json={"query": query, "variables": {"first": min(int(self.params.get("first", 30)), 50)}}).json()
        if data.get("errors"):
            raise RuntimeError(str(data["errors"]))
        edges = data.get("data", {}).get("posts", {}).get("edges", [])
        items = []
        for edge in edges:
            node = edge.get("node", {})
            items.append({
                "title": clean_text(node.get("name")),
                "url": node.get("url"),
                "content": clean_text(node.get("tagline")),
                "author": None,
                "published_at": parse_datetime(node.get("createdAt")),
                "tags": [x["node"]["name"] for x in node.get("topics", {}).get("edges", [])],
                "raw_data": node
            })
        return items

    def _fetch_feed(self):
        topic = self.params.get("topic", "artificial-intelligence")
        default_url = f"https://www.producthunt.com/feed?{urlencode({'topic': topic})}" if topic else "https://www.producthunt.com/feed"
        url = self.params.get("feed_url") or default_url
        limit = int(self.params.get("first", 30))
        parsed = feedparser.parse(self.get(url).content)
        items = []
        for entry in parsed.entries[:limit]:
            raw_summary = (" ".join(x.get("value", "") for x in entry.get("content", []))
                           if entry.get("content") else entry.get("summary", ""))
            text = clean_text(raw_summary)
            if text:
                text = re.sub(r"\s*Discussion\s*\|\s*Link\s*$", "", text).strip() or None
            tags = ["producthunt"]
            if topic:
                tags.append(str(topic))
            items.append({
                "title": clean_text(entry.get("title")) or "(untitled)",
                "url": entry.get("link"),
                "content": text,
                "author": entry.get("author"),
                "published_at": parse_datetime(entry.get("published") or entry.get("updated")),
                "tags": tags,
                "raw_data": {
                    "guid": entry.get("id"),
                    "via": "producthunt_atom",
                    "feed_url": url,
                    "links": [l.get("href") for l in entry.get("links", []) if l.get("href")],
                },
            })
        return items
