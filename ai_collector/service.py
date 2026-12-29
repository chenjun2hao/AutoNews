import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from sqlalchemy import select
from .db import SessionLocal
from .models import Source, ContentItem
from .normalize import canonicalize_url, stable_id
from .collectors import COLLECTORS

_DB_WRITE_LOCK = threading.Lock()

def sync_sources(config_sources):
    with SessionLocal() as db:
        for cfg in config_sources:
            obj = db.get(Source, cfg["source_id"])
            values = {
                "source_name": cfg["source_name"],
                "category": cfg.get("category", "other"),
                "fetch_method": cfg["fetch_method"],
                "source_url": cfg.get("source_url"),
                "feed_url": cfg.get("feed_url"),
                "enabled": int(bool(cfg.get("enabled", True))),
                "priority": int(cfg.get("priority", 3)),
            }
            if obj is None:
                db.add(Source(source_id=cfg["source_id"], **values))
            else:
                for key, value in values.items():
                    setattr(obj, key, value)
        db.commit()

def fetch_source(cfg):
    started = time.monotonic()
    source_id = cfg["source_id"]
    method = cfg["fetch_method"]
    if method not in COLLECTORS:
        raise ValueError(f"Unsupported fetch_method: {method}")
    now = datetime.now(timezone.utc)
    with _DB_WRITE_LOCK, SessionLocal() as db:
        source = db.get(Source, source_id)
        if source:
            source.last_fetched_at = now
            db.commit()
    try:
        records = COLLECTORS[method](cfg).fetch()
        inserted = updated = skipped = 0
        with _DB_WRITE_LOCK, SessionLocal() as db:
            source = db.get(Source, source_id)
            batch_items = {}
            for row in records:
                url = row.get("url")
                title = (row.get("title") or "").strip()
                if not url or not title:
                    skipped += 1
                    continue
                canonical = canonicalize_url(url)
                existing = batch_items.get(canonical)
                if existing is None:
                    existing = db.scalar(select(ContentItem).where(ContentItem.canonical_url == canonical))
                fields = {
                    "item_id": stable_id(source_id, url, title),
                    "source_id": source_id,
                    "source_name": cfg["source_name"],
                    "title": title,
                    "url": url,
                    "canonical_url": canonical,
                    "content": row.get("content"),
                    "author": row.get("author"),
                    "published_at": row.get("published_at"),
                    "collected_at": now,
                    "category": cfg.get("category", "other"),
                    "subcategory": cfg.get("subcategory"),
                    "language": cfg.get("language", "en"),
                    "tags": row.get("tags") or [],
                    "raw_data": row.get("raw_data"),
                }
                if existing:
                    # Keep first-seen source attribution, but refresh mutable fields.
                    for key in ("title", "content", "published_at", "tags", "raw_data"):
                        if fields[key] is not None:
                            setattr(existing, key, fields[key])
                    updated += 1
                else:
                    existing = ContentItem(**fields)
                    db.add(existing)
                    inserted += 1
                batch_items[canonical] = existing
            if source:
                source.last_success_at = now
                source.last_error = None
            db.commit()
        return {"source_id": source_id, "fetched": len(records), "inserted": inserted,
                "updated": updated, "skipped": skipped,
                "elapsed_sec": round(time.monotonic() - started, 2), "error": None}
    except Exception as exc:
        with _DB_WRITE_LOCK, SessionLocal() as db:
            source = db.get(Source, source_id)
            if source:
                source.last_error = str(exc)[:4000]
            db.commit()
        return {"source_id": source_id, "fetched": 0, "inserted": 0, "updated": 0,
                "skipped": 0, "elapsed_sec": round(time.monotonic() - started, 2),
                "error": str(exc)}

def fetch_all(config_sources, enabled_only=True, workers=1, source_ids=None):
    sync_sources(config_sources)
    selected = set(source_ids) if source_ids else None
    queue = [
        cfg for cfg in config_sources
        if (not enabled_only or cfg.get("enabled", True))
        and (selected is None or cfg["source_id"] in selected)
    ]
    if workers and workers > 1 and len(queue) > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(fetch_source, queue))
    return [fetch_source(cfg) for cfg in queue]
