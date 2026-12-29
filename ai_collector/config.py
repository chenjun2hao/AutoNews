from pathlib import Path
import os
import yaml

ROOT = Path(__file__).resolve().parent.parent

def _load_dotenv():
    for candidate in (Path.cwd() / ".env", ROOT / ".env"):
        if not candidate.is_file():
            continue
        for raw in candidate.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key, value = key.strip(), value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            if key:
                os.environ.setdefault(key, value)
        break

_load_dotenv()

def load_sources(path: str | Path | None = None) -> list[dict]:
    path = Path(path) if path else ROOT / "config" / "sources.yaml"
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    sources = data.get("sources", [])
    for source in sources:
        source.setdefault("params", {})
        source.setdefault("enabled", True)
        source.setdefault("priority", 3)
        source.setdefault("update_interval", 3600)
    return sources

def database_url() -> str:
    return os.getenv("DATABASE_URL", "sqlite:///./data/ai_intelligence.db")
