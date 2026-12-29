import feedparser
from .base import BaseCollector
from ..normalize import clean_text, parse_datetime

class RSSCollector(BaseCollector):
    def fetch(self):
        url = self.source.get("feed_url") or self.params.get("feed_url")
        if not url:
            raise ValueError("RSS source is missing feed_url")
        response = self.get(url)
        parsed = feedparser.parse(response.content)
        entries = parsed.entries
        if self.params.get("limit") is not None:
            entries = entries[:max(1, int(self.params["limit"]))]
        items = []
        for entry in entries:
            link = entry.get("link")
            title = clean_text(entry.get("title")) or "(untitled)"
            content = None
            if entry.get("content"):
                content = clean_text(" ".join(x.get("value", "") for x in entry.content))
            content = content or clean_text(entry.get("summary"))
            author = entry.get("author")
            published = parse_datetime(entry.get("published") or entry.get("updated"))
            items.append({
                "title": title, "url": link, "content": content,
                "author": author, "published_at": published,
                "tags": [t.get("term") for t in entry.get("tags", []) if t.get("term")],
                "raw_data": {"guid": entry.get("id"), "feed_url": url}
            })
        return items
