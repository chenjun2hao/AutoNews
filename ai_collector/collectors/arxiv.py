import xml.etree.ElementTree as ET
from urllib.parse import urlencode
from .base import BaseCollector
from ..normalize import clean_text, parse_datetime

ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"

class ArxivCollector(BaseCollector):
    def fetch(self):
        params = {
            "search_query": self.params.get("search_query", "cat:cs.AI"),
            "start": 0, "max_results": min(int(self.params.get("max_results", 100)), 200),
            "sortBy": "submittedDate", "sortOrder": "descending"
        }
        url = "https://export.arxiv.org/api/query?" + urlencode(params)
        root = ET.fromstring(self.get(url).content)
        items = []
        for entry in root.findall(f"{ATOM}entry"):
            link = next((x.attrib.get("href") for x in entry.findall(f"{ATOM}link")
                         if x.attrib.get("rel") == "alternate"), None)
            authors = [x.findtext(f"{ATOM}name") for x in entry.findall(f"{ATOM}author")]
            cats = [x.attrib.get("term") for x in entry.findall(f"{ATOM}category")]
            items.append({
                "title": clean_text(entry.findtext(f"{ATOM}title")) or "(untitled)",
                "url": link or entry.findtext(f"{ATOM}id"),
                "content": clean_text(entry.findtext(f"{ATOM}summary")),
                "author": ", ".join(x for x in authors if x),
                "published_at": parse_datetime(entry.findtext(f"{ATOM}published")),
                "tags": cats,
                "raw_data": {"arxiv_id": entry.findtext(f"{ATOM}id")}
            })
        return items
