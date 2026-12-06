"""Decide whether a scheduled refresh should run today (America/Chicago date).

  python scripts/check_window.py full       # Feb 1 - Jun 15
  python scripts/check_window.py schedule   # Jan 1 - Jun 15
  python scripts/check_window.py monthly    # after Jun 15: first Monday of each month only

Set PRETEND_DATE=2026-08-01 to test with another date. Set FORCE=true to always run
(the manual "Run workflow" button does this). Writes run=true/false for GitHub Actions.
"""

import json
import os
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
kind = sys.argv[1] if len(sys.argv) > 1 else "full"
settings = json.loads((ROOT / "data" / "settings.json").read_text())
today = (date.fromisoformat(os.environ["PRETEND_DATE"]) if os.environ.get("PRETEND_DATE")
         else datetime.now(ZoneInfo("America/Chicago")).date())
md = today.strftime("%m-%d")
if kind == "monthly":
    # Off season (after the schedule window closes, through Dec 31): the Monday run
    # only goes ahead in the first week of the month, so once a month.
    start, end = settings["schedule_refresh_window"][1], "12-31"
    inside = start < md <= end and today.day <= 7
else:
    start, end = settings["full_refresh_window" if kind == "full" else "schedule_refresh_window"]
    inside = start <= md <= end
force = os.environ.get("FORCE", "").lower() == "true"
run = inside or force
msg = (f"{kind} refresh: today is {today} (Central). Window {start} to {end}. "
       + ("Inside the window, running." if inside else ("Outside the window, but forced, so running." if force
          else "Outside the window, so nothing changes.")))
print(msg)
out = os.environ.get("GITHUB_OUTPUT")
if out:
    with open(out, "a") as f:
        f.write(f"run={'true' if run else 'false'}\n")
