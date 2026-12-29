from abc import ABC, abstractmethod
import requests

class BaseCollector(ABC):
    def __init__(self, source: dict):
        self.source = source
        self.params = source.get("params", {})
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "AIIntelligenceCollector/0.1 (+https://example.com; contact admin@example.com)"
        })

    @abstractmethod
    def fetch(self) -> list[dict]:
        raise NotImplementedError

    def get(self, url, **kwargs):
        response = self.session.get(url, timeout=30, **kwargs)
        response.raise_for_status()
        return response

    def post(self, url, **kwargs):
        response = self.session.post(url, timeout=30, **kwargs)
        response.raise_for_status()
        return response
