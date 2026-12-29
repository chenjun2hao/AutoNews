from .rss import RSSCollector
from .arxiv import ArxivCollector
from .huggingface import HuggingFaceCollector
from .github import GitHubCollector, GitHubTrendingCollector
from .gitlab import GitLabCollector
from .hackernews import HackerNewsCollector
from .producthunt import ProductHuntCollector
from .reddit import RedditCollector

COLLECTORS = {
    "rss": RSSCollector,
    "arxiv": ArxivCollector,
    "huggingface": HuggingFaceCollector,
    "github": GitHubCollector,
    "github_trending": GitHubTrendingCollector,
    "gitlab": GitLabCollector,
    "hackernews": HackerNewsCollector,
    "producthunt": ProductHuntCollector,
    "reddit": RedditCollector,
}
