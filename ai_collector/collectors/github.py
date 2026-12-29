import os
import re
from bs4 import BeautifulSoup
from .base import BaseCollector
from ..normalize import parse_datetime, clean_text

def _to_int(text):
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else None

def parse_github_trending_html(html: str, since: str = "daily") -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    items = []
    for art in soup.select("article.Box-row"):
        a = art.select_one("h2 a[href]")
        if not a:
            continue
        full_name = re.sub(r"\s+", "", a["href"]).strip("/")
        if not full_name:
            continue
        desc_tag = art.find("p")
        lang_tag = art.select_one('[itemprop="programmingLanguage"]')
        links = art.select("a.Link--muted")
        stars = _to_int(links[0].get_text(strip=True)) if len(links) > 0 else None
        forks = _to_int(links[1].get_text(strip=True)) if len(links) > 1 else None
        m = re.search(r"([\d,]+)\s+stars\s+(today|this week|this month)", art.get_text(" ", strip=True))
        period_stars = _to_int(m.group(1)) if m else None
        lang = lang_tag.get_text(strip=True) if lang_tag else None
        tags = ["github", "trending", f"stars:{stars or 0}"]
        if lang:
            tags.append(lang)
        if period_stars is not None:
            tags.append(f"stars_{since}:{period_stars}")
        items.append({
            "title": full_name,
            "url": f"https://github.com/{full_name}",
            "content": clean_text(desc_tag.get_text(" ", strip=True)) if desc_tag else None,
            "author": full_name.split("/")[0],
            "published_at": None,
            "tags": tags,
            "raw_data": {
                "stars": stars,
                "forks": forks,
                "language": lang,
                f"stars_{since}": period_stars,
                "since": since,
            },
        })
    return items

class GitHubCollector(BaseCollector):
    def fetch(self):
        headers = {"Accept": "application/vnd.github+json"}
        token = os.getenv("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        params = {
            "q": self.params.get("query", "LLM OR AI"),
            "sort": self.params.get("sort", "updated"),
            "order": self.params.get("order", "desc"),
            "per_page": min(int(self.params.get("per_page", 50)), 100)
        }
        data = self.get("https://api.github.com/search/repositories", headers=headers, params=params).json()
        items = []
        for repo in data.get("items", []):
            items.append({
                "title": repo.get("full_name", "(unknown repository)"),
                "url": repo.get("html_url"),
                "content": clean_text(repo.get("description")),
                "author": (repo.get("owner") or {}).get("login"),
                "published_at": parse_datetime(repo.get("pushed_at") or repo.get("updated_at")),
                "tags": (repo.get("topics") or []) + [f"stars:{repo.get('stargazers_count', 0)}"],
                "raw_data": {"stars": repo.get("stargazers_count"), "language": repo.get("language"),
                             "forks": repo.get("forks_count"), "updated_at": repo.get("updated_at")}
            })
        return items

class GitHubTrendingCollector(BaseCollector):
    def fetch(self):
        since = self.params.get("since", "daily")
        if since not in ("daily", "weekly", "monthly"):
            raise ValueError(f"Unsupported GitHub trending since: {since}")
        base = self.params.get("base_url", "https://github.com/trending").rstrip("/")
        language = (self.params.get("language") or "").strip().strip("/")
        url = f"{base}/{language}" if language else base
        return parse_github_trending_html(self.get(url, params={"since": since}).text, since=since)
