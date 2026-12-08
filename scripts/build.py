"""Refresh the data and rebuild the website.

  python scripts/build.py              full refresh: rosters, stats, schedules, news, RPI, site
  python scripts/build.py --schedule   schedule-only refresh: schedules, results, calendars, site
  python scripts/build.py --render     rebuild the site from the data already saved (no web requests)
  python scripts/build.py --news-backfill 2025-12-01
                                       one-time deep news search back to that date, then rebuild
                                       (add --news-sources school,"Softball on SI" to limit it)

Settings: data/settings.json. For testing, environment variables override:
  SEASON=2026          which college season to show
  AS_OF=2026-04-20     pretend today is this date (for "this week" / "last week")
  TRACKER_BLOCK_DOMAINS=gopoly.com   block a website on purpose to test fallbacks
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tracker import news, rpi, schedule, stats  # noqa: E402
from tracker.players import load_players  # noqa: E402
from tracker.render import render  # noqa: E402
from tracker.util import CENTRAL, DATA, load_json, save_json, slugify, today_central  # noqa: E402


def pick_season(settings: dict, today: date) -> int:
    env = os.environ.get("SEASON")
    if env:
        return int(env)
    s = settings.get("season", "auto")
    if str(s).isdigit():
        return int(s)
    return today.year if today.month <= 7 else today.year + 1


def refresh_stats(players, schools, season, log, crosscheck=False) -> dict:
    path = DATA / "stats" / f"{season}.json"
    previous = load_json(path, {"players": {}, "teams": {}})
    out = {"season": season, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "teams": {}, "players": {}}
    by_school: dict[str, list] = {}
    for p in players:
        by_school.setdefault(p["school"], []).append(p)
    for school_name, plist in by_school.items():
        school = schools.get(school_name)
        if not school or not school.get("stats_url"):
            log.append(f"stats {school_name}: no stats page configured")
            continue
        res = stats.team_stats(school_name, school, season, log, crosscheck=crosscheck, wanted=plist)
        out["teams"][school["slug"]] = {k: res.get(k) for k in ("source", "url", "error", "blocked")}
        for p in plist:
            old = previous["players"].get(p["slug"])
            if "players" not in res:
                if old:
                    out["players"][p["slug"]] = {**old, "stale": True}
                    log.append(f"stats {p['name']}: every source failed; kept data as of {old.get('as_of')}")
                continue
            found = stats.find_player(p, res["players"])
            if not found:
                continue  # no college stats this season (e.g. a freshman before her debut)
            rec = {"hitting": found["hitting"], "pitching": found["pitching"], "source": res["source"],
                   "url": found.get("source_url") or res["url"], "as_of": out["fetched_at"]}
            if res.get("crosscheck"):
                other = stats.find_player(p, res["crosscheck"]["players"])
                if other:
                    diffs = stats.compare(found, other)
                    if diffs:
                        log.append(f"stats {p['name']}: {res['source']} and {res['crosscheck']['source']} differ: "
                                   + "; ".join(diffs) + f" (using {res['source']})")
            out["players"][p["slug"]] = rec
    save_json(path, out)
    return out


def refresh_schedules(players, schools, season, log) -> dict:
    path = DATA / "schedules" / f"{season}.json"
    previous = load_json(path, {"teams": {}})
    out = {"season": season, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "teams": {}}
    for school_name in sorted({p["school"] for p in players if p.get("active", True)}):
        school = schools.get(school_name)
        if not school or not school.get("schedule_url"):
            log.append(f"schedule {school_name}: no schedule page configured")
            continue
        res = schedule.team_schedule(school_name, school, season, log)
        old = previous["teams"].get(school["slug"])
        if "games" in res:
            out["teams"][school["slug"]] = {**res, "fetched_at": out["fetched_at"]}
        elif old and schedule.home_mismatch(old.get("games", []), school):
            # A saved copy that turns out to be another school's schedule is dropped, not kept.
            log.append(f"schedule {school_name}: saved schedule dropped, "
                       f"{schedule.home_mismatch(old.get('games', []), school)}")
        elif old:
            out["teams"][school["slug"]] = {**old, "stale": True}
            log.append(f"schedule {school_name}: every source failed; kept schedule from {old.get('fetched_at')}")
    save_json(path, out)
    return out


def refresh_news(players, schools, settings, log, backfill_since=None, only_sources=None) -> dict:
    active = [p for p in players if p.get("active", True)]
    items = news.collect(active, schools, log, settings.get("news_max_age_days", 450),
                         backfill_since=backfill_since, only_sources=only_sources)
    # The archive keeps every item ever found (SPEC 3c); the page shows the newest 25.
    previous = load_json(DATA / "news.json", {"items": []})["items"]
    merged = {i["url"]: i for i in previous}
    for i in items:
        merged[i["url"]] = {**merged.get(i["url"], {}), **i}
    keep = sorted(merged.values(), key=lambda i: i.get("date") or "", reverse=True)
    out = {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": keep}
    save_json(DATA / "news.json", out)
    return out


def refresh_rpi(players, schools, season, sched, log) -> dict:
    tracked = {}
    for p in players:
        school = schools.get(p["school"], {})
        if school.get("rpi") is False:  # junior colleges aren't in the NCAA RPI
            continue
        games = sched["teams"].get(school.get("slug"), {}).get("games", [])
        tracked[p["school"]] = {"rpi_name": school.get("rpi_name", p["school"]),
                                "games_played": schedule.record(games)["games_played"]}
    confs = sorted({s.get("conference", "") for s in schools.values()} |
                   {"SEC", "ACC", "Big 12", "Big Ten", "Pac-12", "ASUN", "AAC", "Sun Belt", "CUSA", "MVC",
                    "WCC", "Big Sky", "SoCon", "CAA", "MAAC", "OVC", "SWAC", "MEAC", "NEC", "Patriot",
                    "Horizon", "Summit", "WAC", "MWC", "A-10", "America East", "Southland"})
    out = rpi.gather(season, tracked, confs, log)
    out["fetched_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    save_json(DATA / "rpi.json", out)
    return out


def refresh_social(schools, players, log) -> None:
    """Official softball X accounts, as linked from each school's own pages (no key)."""
    from tracker import social
    out = {}  # rebuilt each run so a removed or corrected link doesn't linger
    for school_name in sorted({p["school"] for p in players if p.get("active", True)}):
        school = schools.get(school_name, {})
        h = social.find_handle(school, log, school_name)
        if h:
            out[school["slug"]] = {"x": h}
    save_json(DATA / "social.json", out)


def refresh_legends(log) -> None:
    """Photo and bio details for the legend cards (e.g. the Cheetahs coach)."""
    from tracker import rosters
    out = load_json(DATA / "legends.resolved.json", {})
    for lg in load_json(DATA / "legends.json", []):
        if not lg.get("roster_url"):
            continue
        info = rosters.read_bio(lg["roster_url"], [lg["name"]])
        if info.get("bio_error"):
            log.append(f"legend {lg['name']}: bio page not read ({info['bio_error']}); kept last good copy")
            continue
        out[lg["name"]] = {k: info.get(k) for k in ("headshot_url", "position", "hometown", "high_school")}
        log.append(f"legend {lg['name']}: photo {'found' if info.get('headshot_url') else 'not found'}")
    save_json(DATA / "legends.resolved.json", out)


def snapshot(season: int, stats_data: dict) -> None:
    """Save this run's stats so next week's build can show a weekly line."""
    day = today_central().isoformat()
    save_json(DATA / "history" / str(season) / f"{day}.json", stats_data["players"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--schedule", action="store_true", help="schedule-only refresh")
    ap.add_argument("--offseason", action="store_true", help="monthly off-season refresh: rosters, schedules, news (no stats)")
    ap.add_argument("--render", action="store_true", help="rebuild the site from saved data only")
    ap.add_argument("--news-backfill", metavar="YYYY-MM-DD",
                    help="one-time deep news search back to this date (no other refreshes)")
    ap.add_argument("--news-sources", default=None,
                    help='with --news-backfill: comma list of "school" and/or national outlet names')
    ap.add_argument("--crosscheck", action="store_true", help="also read the fallback stats source and log differences")
    args = ap.parse_args()

    settings = load_json(DATA / "settings.json", {})
    real_today = today_central()
    season = pick_season(settings, real_today)
    log: list[str] = []
    started = datetime.now(CENTRAL)
    mode = ("render" if args.render else "schedule" if args.schedule
            else "news-backfill" if args.news_backfill
            else "offseason" if args.offseason else "full")
    log.append(f"mode {mode}, season {season}")

    if mode in ("full", "offseason") and not os.environ.get("SKIP_ROSTER_CHECK"):
        print(f"[{datetime.now():%H:%M:%S}] start: roster check", flush=True)
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "discover_rosters.py")],
                           capture_output=True, text=True)
        log.append("roster check: " + ("ok" if r.returncode == 0 else "failed: " + r.stderr[-300:]))

    players, schools = load_players()
    failures: list[str] = []

    def stage(name, fn, *a, **kw):
        """Run one part of the refresh. A crash is logged; the rest still runs.

        Prints a line when each part starts and ends, so a running job's log
        shows progress (the full report still prints at the end)."""
        started = time.monotonic()
        print(f"[{datetime.now():%H:%M:%S}] start: {name}", flush=True)
        try:
            result = fn(*a, **kw)
            print(f"[{datetime.now():%H:%M:%S}] done: {name} ({time.monotonic() - started:.0f}s)", flush=True)
            return result
        except Exception:  # noqa: BLE001
            import traceback
            failures.append(name)
            log.append(f"ERROR in {name}:\n\n```\n{traceback.format_exc()}```")
            print(f"[{datetime.now():%H:%M:%S}] FAILED: {name} ({time.monotonic() - started:.0f}s)", flush=True)
            return None

    if mode in ("full", "schedule", "offseason"):
        sched = stage("schedules", refresh_schedules, players, schools, season, log) \
            or load_json(DATA / "schedules" / f"{season}.json", {"teams": {}})
    else:
        sched = load_json(DATA / "schedules" / f"{season}.json", {"teams": {}})
    if mode in ("full", "schedule", "offseason"):
        from tracker import odds
        stage("win odds", odds.refresh, sched, load_json(DATA / "schools.json", {}), season, log)

    if mode == "full":
        cur = stage("stats", refresh_stats, players, schools, season, log, crosscheck=args.crosscheck)
        if cur and not os.environ.get("SEASON"):  # test builds don't write history
            snapshot(season, cur)
        # Last season's final stats, shown for returning players until they play this season.
        if not (DATA / "stats" / f"{season - 1}.json").exists():
            stage("last season stats", refresh_stats, players, schools, season - 1, log)
        if not (DATA / "schedules" / f"{season - 1}.json").exists():
            stage("last season schedules", refresh_schedules, players, schools, season - 1, log)
    if mode == "full":
        from tracker import illinois
        stage("illinois stats", illinois.refresh, season, log)
    if mode in ("full", "offseason"):
        # Last season's final stats for the Illinois Players page: fetched once, then kept.
        # Later runs refetch only schools with players still missing stats (a newly
        # added player, or a school whose stats came from a conference page).
        from tracker import illinois
        recheck = illinois.schools_to_recheck(season - 1)
        if recheck is None:
            stage("illinois last season stats", illinois.refresh, season - 1, log)
        elif recheck:
            log.append("illinois last season stats: rechecking " + ", ".join(sorted(recheck)))
            stage("illinois last season stats", illinois.refresh, season - 1, log, only=recheck)
    if mode in ("full", "offseason"):
        # Off season: no stats (fall games don't count) and no RPI, just rosters, news and links.
        stage("legends", refresh_legends, log)
        stage("x accounts", refresh_social, schools, players, log)
        stage("news", refresh_news, players, schools, settings, log)
    if mode == "news-backfill":
        since = datetime.fromisoformat(args.news_backfill).replace(tzinfo=timezone.utc)
        only = {x.strip() for x in args.news_sources.split(",")} if args.news_sources else None
        stage("news backfill", refresh_news, players, schools, settings, log,
              backfill_since=since, only_sources=only)
    if mode == "full":
        stage("rpi", refresh_rpi, players, schools, season, sched, log)

    stage("site", render, season=season, settings=settings, log=log)

    finished = datetime.now(CENTRAL)
    lines = [f"# Build log", "", f"Started {started:%a %b %-d, %Y %-I:%M %p} CT, "
             f"finished {finished:%-I:%M %p} CT. Mode: {mode}. Season: {season}.", ""]
    lines += [f"- {l}" for l in log]
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / "build-log.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    if failures:
        print(f"FAILED parts: {', '.join(failures)} (see reports/build-log.md)", file=sys.stderr)
        return 1  # GitHub then emails the repo owner; the site keeps its previous data
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "scripts"))
    raise SystemExit(main())
