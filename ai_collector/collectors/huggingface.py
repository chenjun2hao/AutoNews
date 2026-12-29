import re
from bs4 import BeautifulSoup
from .base import BaseCollector
from ..normalize import clean_text, parse_datetime

def _parse_count(text):
    if not text:
        return None
    m = re.match(r"^([\d.,]+)\s*([kKmM]?)$", text.strip())
    if not m:
        return None
    value = float(m.group(1).replace(",", ""))
    mult = {"": 1, "k": 1000, "m": 1000000}[m.group(2).lower()]
    return int(value * mult)

def parse_hf_trending_html(html: str, limit: int = 50) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    items, seen = [], set()
    for art in soup.find_all("article"):
        h3 = art.select_one('h3 a[href^="/papers/"]')
        if not h3:
            continue
        href = h3["href"].rstrip("/")
        paper_id = href.split("/")[-1]
        if paper_id in seen or not re.match(r"^\d{4}\.\d{4,5}$", paper_id):
            continue
        seen.add(paper_id)
        p_tag = art.find("p")
        text = art.get_text(" ", strip=True)
        up_m = re.search(r"Upvote\s*([\d.,]+[kKmM]?)", text)
        pub_m = re.search(r"Published on ([A-Za-z]+ \d{1,2}, \d{4})", text)
        gh = art.select_one('a[href^="https://github.com/"]')
        upvotes = _parse_count(up_m.group(1)) if up_m else None
        tags = ["huggingface", "paper", "trending"]
        if upvotes is not None:
            tags.append(f"upvotes:{upvotes}")
        items.append({
            "title": clean_text(h3.get_text(" ", strip=True)) or paper_id,
            "url": f"https://huggingface.co{href}" if href.startswith("/") else href,
            "content": clean_text(p_tag.get_text(" ", strip=True)) if p_tag else None,
            "author": None,
            "published_at": parse_datetime(pub_m.group(1)) if pub_m else None,
            "tags": tags,
            "raw_data": {
                "arxiv_id": paper_id,
                "upvotes": upvotes,
                "github_url": gh["href"] if gh else None,
                "via": "huggingface_trending_page",
            },
        })
        if len(items) >= limit:
            break
    return items

class HuggingFaceCollector(BaseCollector):
    def fetch(self):
        kind = self.params.get("kind", "papers")
        if kind == "papers":
            return self._fetch_papers()
        if kind == "trending":
            return self._fetch_trending_papers()
        if kind in ("models", "spaces"):
            return self._fetch_hub(kind)
        raise ValueError(f"Unsupported Hugging Face kind: {kind}")

    def _fetch_papers(self):
        endpoint = self.params.get("endpoint", "https://huggingface.co/api/daily_papers")
        limit = int(self.params.get("limit", 100))
        data = self.get(endpoint, params={"limit": limit}).json()
        rows = data if isinstance(data, list) else data.get("papers", [])
        items = []
        for row in rows[:limit]:
            paper = row.get("paper", row)
            paper_id = paper.get("id") or paper.get("paper_id")
            title = paper.get("title") or row.get("title") or "(untitled)"
            upvotes = row.get("upvotes", paper.get("upvotes"))
            tags = ["huggingface", "paper"]
            if upvotes is not None:
                tags.append(f"upvotes:{upvotes}")
            items.append({
                "title": clean_text(title),
                "url": f"https://huggingface.co/papers/{paper_id}" if paper_id else row.get("url"),
                "content": clean_text(paper.get("summary") or row.get("summary")),
                "author": ", ".join(a.get("name", "") if isinstance(a, dict) else str(a)
                                    for a in paper.get("authors", [])) or None,
                "published_at": parse_datetime(row.get("publishedAt") or paper.get("publishedAt")),
                "tags": tags,
                "raw_data": row
            })
        return items

    def _fetch_trending_papers(self):
        url = self.params.get("endpoint", "https://huggingface.co/papers/trending")
        limit = int(self.params.get("limit", 50))
        return parse_hf_trending_html(self.get(url).text, limit=limit)

    def _fetch_hub(self, kind):
        endpoint = self.params.get("endpoint", f"https://huggingface.co/api/{kind}")
        limit = int(self.params.get("limit", 50))
        params = {
            "sort": self.params.get("sort", "trendingScore"),
            "direction": -1,
            "limit": limit,
            "full": "true",
        }
        if self.params.get("search"):
            params["search"] = self.params["search"]
        if self.params.get("filter"):
            params["filter"] = self.params["filter"]
        data = self.get(endpoint, params=params).json()
        items = []
        prefix = "https://huggingface.co/spaces/" if kind == "spaces" else "https://huggingface.co/"
        for row in data[:limit]:
            repo_id = row.get("id")
            if not repo_id:
                continue
            pipeline = row.get("pipeline_tag") or (row.get("sdk") if kind == "spaces" else None)
            likes = row.get("likes", 0)
            meta = [f"likes={likes}", f"trending={row.get('trendingScore', 0)}"]
            if row.get("downloads") is not None:
                meta.append(f"downloads={row['downloads']}")
            if pipeline:
                meta.append(str(pipeline))
            desc = (row.get("cardData") or {}).get("short_description")
            tags = ["huggingface", kind, f"stars:{likes}"]
            if pipeline:
                tags.append(str(pipeline))
            items.append({
                "title": repo_id,
                "url": f"{prefix}{repo_id}",
                "content": clean_text(desc) or " | ".join(meta),
                "author": row.get("author") or repo_id.split("/")[0],
                "published_at": parse_datetime(row.get("lastModified") or row.get("createdAt")),
                "tags": tags,
                "raw_data": {
                    "id": repo_id,
                    "likes": likes,
                    "trendingScore": row.get("trendingScore"),
                    "downloads": row.get("downloads"),
                    "pipeline_tag": row.get("pipeline_tag"),
                    "sdk": row.get("sdk"),
                    "createdAt": row.get("createdAt"),
                    "lastModified": row.get("lastModified"),
                },
            })
        return items
