"""Add the news items from other copies of news.json into data/news.json.

  python scripts/merge_news.py other1.json [other2.json ...]

Items are matched by link. Nothing is ever removed (the archive keeps every item).
Used by the news backfill workflow, and handy for combining results by hand.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tracker.util import DATA, load_json, save_json  # noqa: E402


def main(paths: list[str]) -> int:
    target = DATA / "news.json"
    merged = {i["url"]: i for i in load_json(target, {"items": []})["items"]}
    before = len(merged)
    for p in paths:
        for item in load_json(Path(p), {"items": []})["items"]:
            merged[item["url"]] = {**merged.get(item["url"], {}), **item}
    items = sorted(merged.values(), key=lambda i: i.get("date") or "", reverse=True)
    save_json(target, {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": items})
    print(f"news.json: {before} items before, {len(items)} after")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
