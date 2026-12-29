import os
from urllib.parse import urlparse
import feedparser
from .base import BaseCollector
from ..normalize import clean_text, parse_datetime

def _default_ua():
    return os.getenv("REDDIT_USER_AGENT") or "script:ai_intelligence_collector:v0.1 (contact: admin@example.com)"

class RedditCollector(BaseCollector):
    def __init__(self, source: dict):
        super().__init__(source)
        self.session.headers.update({"User-Agent": _default_ua()})

    def fetch(self):
        subreddit = self.params.get("subreddit") or self._subreddit_from_url()
        if not subreddit:
            raise ValueError("Reddit source is missing params.subreddit")
        sort = self.params.get("sort", "hot")
        limit = min(int(self.params.get("limit", 25)), 100)
        client_id = os.getenv("REDDIT_CLIENT_ID")
        client_secret = os.getenv("REDDIT_CLIENT_SECRET")
        if client_id and client_secret:
            return self._fetch_oauth(subreddit, sort, limit, client_id, client_secret)
        return self._fetch_anonymous(subreddit, sort, limit)

    def _subreddit_from_url(self):
        feed_url = self.source.get("feed_url")
        if not feed_url:
            return None
        parts = [p for p in urlparse(feed_url).path.split("/") if p]
        if "r" in parts:
            idx = parts.index("r")
            if idx + 1 < len(parts):
                return parts[idx + 1]
        return None

    def _fetch_oauth(self, subreddit, sort, limit, client_id, client_secret):
        token_resp = self.session.post(
            "https://www.reddit.com/api/v1/access_token",
            auth=(client_id, client_secret),
            data={"grant_type": "client_credentials"},
            timeout=30,
        )
        token_resp.raise_for_status()
        token = token_resp.json().get("access_token")
        if not token:
            raise RuntimeError("Reddit OAuth token response did not contain access_token")
        params = {"limit": limit, "raw_json": 1}
        if sort == "top" and self.params.get("t"):
            params["t"] = self.params["t"]
        resp = self.get(
            f"https://oauth.reddit.com/r/{subreddit}/{sort}",
            headers={"Authorization": f"Bearer {token}"},
            params=params,
        )
        children = resp.json().get("data", {}).get("children", [])
        return [self._map_post(c.get("data", {})) for c in children if c.get("data")]

    def _fetch_anonymous(self, subreddit, sort, limit):
        errors = []
        try:
            params = {"limit": limit, "raw_json": 1}
            resp = self.get(f"https://www.reddit.com/r/{subreddit}/{sort}.json", params=params)
            children = resp.json().get("data", {}).get("children", [])
            return [self._map_post(c.get("data", {})) for c in children if c.get("data")]
        except Exception as exc:
            errors.append(f"json: {exc}")
        try:
            parsed = feedparser.parse(self.get(f"https://www.reddit.com/r/{subreddit}/{sort}.rss").content)
            if parsed.entries:
                return [
                    {
                        "title": clean_text(e.get("title")) or "(untitled)",
                        "url": e.get("link"),
                        "content": clean_text(e.get("summary")),
                        "author": e.get("author"),
                        "published_at": parse_datetime(e.get("published") or e.get("updated")),
                        "tags": [f"subreddit:{subreddit}"],
                        "raw_data": {"guid": e.get("id"), "via": "reddit_rss"},
                    }
                    for e in parsed.entries[:limit]
                ]
            errors.append("rss: 0 entries")
        except Exception as exc:
            errors.append(f"rss: {exc}")
        raise RuntimeError(
            f"Reddit anonymous fetch blocked/failed ({'; '.join(errors)}). "
            "Set REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET and REDDIT_USER_AGENT for OAuth."
        )

    def _map_post(self, p):
        permalink = p.get("permalink") or ""
        reddit_url = f"https://www.reddit.com{permalink}" if permalink.startswith("/") else permalink
        outbound = p.get("url_overridden_by_dest") or p.get("url")
        url = outbound if outbound and not outbound.startswith("https://www.reddit.com/gallery") else (reddit_url or outbound)
        tags = [f"subreddit:{p.get('subreddit') or self.params.get('subreddit', '')}"]
        if p.get("link_flair_text"):
            tags.append(str(p["link_flair_text"]))
        return {
            "title": clean_text(p.get("title")) or "(untitled)",
            "url": url or reddit_url,
            "content": clean_text(p.get("selftext")),
            "author": p.get("author"),
            "published_at": parse_datetime(p.get("created_utc")),
            "tags": tags,
            "raw_data": {
                "id": p.get("id"),
                "subreddit": p.get("subreddit"),
                "score": p.get("score"),
                "num_comments": p.get("num_comments"),
                "reddit_url": reddit_url,
                "outbound_url": outbound,
            },
        }
