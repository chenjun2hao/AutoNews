import os
from .base import BaseCollector
from ..normalize import clean_text, parse_datetime

class GitLabCollector(BaseCollector):
    def fetch(self):
        endpoint = self.params.get("endpoint", "https://gitlab.com/api/v4/projects")
        headers = {}
        token = os.getenv("GITLAB_TOKEN")
        if token:
            headers["PRIVATE-TOKEN"] = token
        base_query = {
            "order_by": self.params.get("order_by", "last_activity_at"),
            "sort": self.params.get("sort", "desc"),
            "per_page": min(int(self.params.get("per_page", 30)), 100),
            "archived": self.params.get("archived", "false"),
        }
        for key in ("search", "topic"):
            if self.params.get(key):
                base_query[key] = self.params[key]
        queries = self.params.get("queries") or [base_query]

        seen, items = set(), []
        for extra in queries:
            q = {**base_query, **extra}
            data = self.get(endpoint, headers=headers, params=q).json()
            for p in data:
                web_url = p.get("web_url")
                if not web_url or web_url in seen:
                    continue
                seen.add(web_url)
                path = p.get("path_with_namespace") or p.get("name") or "(unknown)"
                namespace = (p.get("namespace") or {}).get("full_path") or path.split("/")[0]
                items.append({
                    "title": path,
                    "url": web_url,
                    "content": clean_text(p.get("description")),
                    "author": namespace,
                    "published_at": parse_datetime(p.get("last_activity_at") or p.get("created_at")),
                    "tags": list(p.get("topics") or [])[:10] + [f"stars:{p.get('star_count', 0)}"],
                    "raw_data": {
                        "id": p.get("id"),
                        "stars": p.get("star_count"),
                        "forks": p.get("forks_count"),
                        "created_at": p.get("created_at"),
                        "last_activity_at": p.get("last_activity_at"),
                        "default_branch": p.get("default_branch"),
                    },
                })
        return items
