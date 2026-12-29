import argparse
import json
import os
import sys
from pathlib import Path
import requests
from sqlalchemy import select, desc
from .config import load_sources
from .db import init_db, SessionLocal
from .models import ContentItem, Source
from .service import fetch_all, sync_sources
from .opml import import_opml_to_yaml
from .scheduler import run_scheduler

def _check_source_ids(parser, sources, only):
    if not only:
        return
    known = {s["source_id"] for s in sources}
    unknown = sorted(set(only) - known)
    if unknown:
        parser.error(f"Unknown source_id(s): {', '.join(unknown)}")

def main():
    parser = argparse.ArgumentParser(
        prog="ai-collector",
        description="AI information source collector",
        epilog="--config 需放在子命令之前，例如: ai-collector --config config/sources.yaml check",
    )
    parser.add_argument("--config", default="config/sources.yaml")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="initialize database and sync source registry")
    fetch_p = sub.add_parser("fetch", help="run one collection round")
    fetch_p.add_argument("--source", dest="only", action="append",
                         help="only fetch this source_id (repeatable; includes disabled sources)")
    fetch_p.add_argument("--workers", type=int, default=8, help="parallel fetch workers (default: 8)")
    fetch_p.add_argument("--strict", action="store_true", help="exit 1 if any source errors or returns 0 items")
    check_p = sub.add_parser("check", help="verify sources end-to-end; exit 1 on failure")
    check_p.add_argument("--source", dest="only", action="append",
                         help="only check this source_id (repeatable; includes disabled sources)")
    check_p.add_argument("--workers", type=int, default=8, help="parallel check workers (default: 8)")
    run_p = sub.add_parser("run", help="run scheduled collection")
    sub.add_parser("sources", help="list configured sources")
    latest = sub.add_parser("latest", help="show latest collected items")
    latest.add_argument("--limit", type=int, default=20)
    opml = sub.add_parser("import-opml", help="download/import GenAI Brief OPML into source config")
    opml.add_argument("--url", default=os.getenv("GENAI_BRIEF_OPML_URL",
        "https://www.genaibrief.com/ai-news/sources.opml"))
    opml.add_argument("--output", default="config/sources.opml.yaml",
                      help="output YAML path (default: config/sources.opml.yaml)")
    args = parser.parse_args()

    if args.command == "import-opml" and not Path(args.config).exists():
        sources = []
    else:
        sources = load_sources(args.config)
    init_db()
    sync_sources(sources)

    if args.command == "init":
        print("Database initialized and source registry synchronized.")
        return 0
    if args.command == "fetch":
        _check_source_ids(parser, sources, args.only)
        results = fetch_all(sources, enabled_only=not args.only,
                            workers=max(1, args.workers), source_ids=args.only)
        for result in results:
            print(json.dumps(result, ensure_ascii=False, default=str), flush=True)
        failed = any(r["error"] or r["fetched"] == 0 for r in results)
        return 1 if (args.strict and failed) else 0
    if args.command == "check":
        _check_source_ids(parser, sources, args.only)
        results = fetch_all(sources, enabled_only=not args.only,
                            workers=max(1, args.workers), source_ids=args.only)
        passed = failed = 0
        for r in results:
            if r["error"] is None and r["fetched"] > 0:
                passed += 1
                print(f"OK   {r['source_id']:32} fetched={r['fetched']:<4} "
                      f"inserted={r['inserted']:<4} updated={r['updated']:<4} ({r['elapsed_sec']}s)", flush=True)
            else:
                failed += 1
                reason = r["error"] or "0 items returned"
                print(f"FAIL {r['source_id']:32} {reason}", flush=True)
        print(f"Summary: {passed} passed, {failed} failed.")
        return 1 if failed else 0
    if args.command == "run":
        run_scheduler(sources)
        return 0
    if args.command == "sources":
        with SessionLocal() as db:
            for cfg in sorted(sources, key=lambda s: (s.get("category", "other"), s["source_id"])):
                s = db.get(Source, cfg["source_id"])
                status = "never_fetched" if not s or not s.last_success_at else ("error" if s.last_error else "ok")
                print(f"{cfg['source_id']:32} {cfg.get('category', 'other'):14} "
                      f"enabled={str(bool(cfg.get('enabled', True))):5} method={cfg['fetch_method']:16} status={status}")
        return 0
    if args.command == "latest":
        with SessionLocal() as db:
            rows = db.scalars(select(ContentItem).order_by(desc(ContentItem.collected_at)).limit(max(1, args.limit)))
            for x in rows:
                print(f"[{x.category}] {x.title}\n  {x.url}\n  source={x.source_name} published={x.published_at}\n")
        return 0
    if args.command == "import-opml":
        output = args.output
        response = requests.get(args.url, timeout=30, headers={"User-Agent": "AIIntelligenceCollector/0.1"})
        response.raise_for_status()
        count = import_opml_to_yaml(response.content, output, merge=True)
        sync_sources(load_sources(output))
        print(f"Imported {count} feed outlines into {output} and synchronized database.")
        print(f"Run checks with: python -m ai_collector.cli --config {output} check")
        return 0
    return 0

if __name__ == "__main__":
    sys.exit(main())
