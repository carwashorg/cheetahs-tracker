"""Illinois Players: D1 players from Illinois (classes of 2025 and 2026) who
aren't Cheetahs alumni. One sortable list with headline stats, kept apart from
the Cheetahs cards, leaderboards, news and calendars.

Reads   data/illinois.json          (the list you edit)
        data/illinois-schools.json  (each school's athletics site and conference)
        data/schools.json           (the Cheetahs schools; used first when a school is in both)
Writes  data/illinois/stats-<season>.json
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from urllib.parse import urljoin

from . import fetch, nuxt, stats
from .util import DATA, load_json, save_json, slugify

# Bump when the stats reading changes in a way that could find players it missed
# before: off-season runs then recheck schools with players still missing stats.
# 2: names on pop-up-link tables (NIU); past-season names on Sidearm nextgen pages (SIU).
READER_VERSION = 2

STATS_PATTERNS = [
    "{site}/sports/softball/stats/{season}",               # Sidearm (most schools)
    "{site}/sports/softball/cumestats/season/{season}/",   # WMT (some Power 4 sites)
    "{site}/sports/softball/stats/season/{season_span}",   # WMT, e.g. Iowa: .../season/2025-26
]


def load() -> tuple[list[dict], dict]:
    players = [p for p in load_json(DATA / "illinois.json", []) if p.get("active", True)]
    cheetahs_schools = load_json(DATA / "schools.json", {})
    for p in players:
        p["slug"] = slugify(p["name"])
    schools = load_json(DATA / "illinois-schools.json", {})
    # A school the Cheetahs tracker already knows keeps its tested settings.
    for name, s in cheetahs_schools.items():
        if name in schools:
            schools[name] = {**schools[name], **s}
    return players, schools


def school_for(player: dict, season: int) -> str:
    return player.get("past_schools", {}).get(str(season), player["school"])


def _roster_people(url: str) -> list[dict]:
    """Players on a Sidearm 'nextgen' roster page: first, last and jersey number."""
    data = nuxt.page_data(fetch.get(url).text)
    out, seen = [], set()
    for d in nuxt.walk(data) if data is not None else []:
        first, last, num = d.get("firstName"), d.get("lastName"), d.get("jerseyNumber")
        if isinstance(first, str) and isinstance(last, str) and isinstance(num, (str, int)) and str(num).strip():
            key = (first, last, str(num))
            if key not in seen:
                seen.add(key)
                out.append({"first": first.strip(), "last": last.strip(), "jersey": str(num).strip().lstrip("0") or "0"})
    return out


def _is_past(season: int) -> bool:
    today = date.today()
    return season < today.year + (1 if today.month >= 8 else 0)


def fix_past_names(name: str, school: dict, season: int, players: list[dict], log: list[str]) -> list[dict]:
    """Sidearm 'nextgen' stats pages label every season with today's roster, matched by
    jersey number. For a past season, a player who has since left shows up under the
    name of whoever wears her number now (Hailey Lucas's 2026 line at Southern Illinois
    reads "Edwards, Tylen"), or as a bare number if nobody does. This re-labels each line
    with that season's roster, by jersey number."""
    if not _is_past(season) or not any(p.get("nextgen") for p in players):
        return players
    site = school.get("athletics_site", "").rstrip("/")
    try:
        now = _roster_people(f"{site}/sports/softball/roster")
        then = _roster_people(f"{site}/sports/softball/roster/{season}")
    except fetch.FetchError as exc:
        log.append(f"illinois stats {name} {season}: couldn't read rosters to check names ({exc}); names left as shown")
        return players
    if not now or not then:
        log.append(f"illinois stats {name} {season}: rosters had no jersey numbers; names left as shown")
        return players
    jersey_now = {stats.normalize_name(f"{p['last']}, {p['first']}"): p["jersey"] for p in now}
    jersey_now.update({stats.normalize_name(f"{p['first']} {p['last']}"): p["jersey"] for p in now})
    name_then = {p["jersey"]: f"{p['first']} {p['last']}" for p in then}
    fixed = []
    for p in players:
        shown = p["name"]
        if re.fullmatch(r"\d{1,2}", shown):
            jersey = shown.lstrip("0") or "0"
        else:
            jersey = jersey_now.get(stats.normalize_name(shown))
        real = name_then.get(jersey) if jersey else None
        if real and not stats.name_forms(shown) & stats.name_forms(real):
            log.append(f"illinois stats {name} {season}: #{jersey} \"{shown}\" is {real} on the {season} roster")
            p = {**p, "name": real, "url": None}
        fixed.append(p)
    return fixed


def team_stats(name: str, school: dict, season: int, log: list[str]) -> dict:
    """Try the school's own stats page (known URL, then common patterns), then the conference site."""
    urls = []
    if school.get("stats_url"):
        urls.append(school["stats_url"])
    if school.get("athletics_site"):
        urls += [u.replace("{site}", school["athletics_site"]) for u in STATS_PATTERNS]
    for u in dict.fromkeys(urls):
        try:
            players, url = stats.school_site({**school, "stats_url": u}, season)
            players = fix_past_names(name, school, season, players, log)
            log.append(f"illinois stats {name} {season}: using school site ({url})")
            return {"players": players, "source": "School athletics site", "url": url}
        except fetch.FetchError as exc:
            log.append(f"illinois stats {name} {season}: school site failed: {exc}")
    try:
        players, url = stats.conference_site(name, school, season)
        log.append(f"illinois stats {name} {season}: using conference site ({url})")
        return {"players": players, "source": "Conference website", "url": url}
    except fetch.FetchError as exc:
        log.append(f"illinois stats {name} {season}: conference site failed: {exc}")
    return {"error": "all sources failed"}


def schools_to_recheck(season: int) -> set[str] | None:
    """For a finished season: which schools to fetch again.

    None means the season's file doesn't exist yet (fetch every school).
    Otherwise: schools of players with no stats in the file, where that school
    was never fetched or its stats didn't come from the school's own site
    (conference pages can leave out part-time players), or was read by an older
    version of the stats reader (READER_VERSION). Players at schools whose own
    stats page was read by the current reader and who still aren't in it didn't play.
    """
    path = DATA / "illinois" / f"stats-{season}.json"
    if not path.exists():
        return None
    saved = load_json(path, {"players": {}, "teams": {}})
    players, _ = load()
    out = set()
    for p in players:
        if p["class"] >= season or p["slug"] in saved.get("players", {}):
            continue
        name = school_for(p, season)
        team = saved.get("teams", {}).get(name) or {}
        if team.get("source") != "School athletics site" or team.get("reader", 1) < READER_VERSION:
            out.add(name)
    return out


def refresh(season: int, log: list[str], only: set[str] | None = None) -> dict:
    """Fetch a season's stats. With `only`, fetch just those schools and keep the rest of the saved file."""
    players, schools = load()
    path = DATA / "illinois" / f"stats-{season}.json"
    previous = load_json(path, {"players": {}, "teams": {}})
    out = {"season": season, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "teams": {}, "players": {}}
    by_school: dict[str, list] = {}
    for p in players:
        if p["class"] < season:  # the class of 2026 plays its first season in 2027
            by_school.setdefault(school_for(p, season), []).append(p)
    if only is not None:
        by_school = {k: v for k, v in by_school.items() if k in only}
        refetched = {p["slug"] for plist in by_school.values() for p in plist}
        out["teams"] = {k: v for k, v in previous.get("teams", {}).items() if k not in by_school}
        out["players"] = {k: v for k, v in previous.get("players", {}).items() if k not in refetched}
    total = len(by_school)
    for i, (name, plist) in enumerate(sorted(by_school.items()), 1):
        print(f"  illinois stats {season}: school {i} of {total}: {name}", flush=True)
        school = schools.get(name)
        if not school:
            log.append(f"illinois stats {name}: school missing from data/illinois-schools.json")
            continue
        res = team_stats(name, school, season, log)
        out["teams"][name] = {**{k: res.get(k) for k in ("source", "url", "error")}, "reader": READER_VERSION}
        for p in plist:
            if "players" not in res:
                if previous["players"].get(p["slug"]):
                    out["players"][p["slug"]] = {**previous["players"][p["slug"]], "stale": True}
                continue
            found = stats.find_player(p, res["players"])
            if not found:
                log.append(f"illinois stats {p['name']}: not in {name}'s {season} stats (may not have played)")
                continue
            url = found.get("url")
            out["players"][p["slug"]] = {
                "school": name, "hitting": found["hitting"], "pitching": found["pitching"],
                "profile_url": urljoin(school.get("athletics_site", "") + "/", url) if url else None,
                "source": res["source"], "url": res["url"], "as_of": out["fetched_at"]}
    save_json(path, out)
    found = len(out["players"])
    log.append(f"illinois stats {season}: {found} players with stats across {len(out['teams'])} schools")
    return out


def rows(season: int) -> list[dict]:
    """One row per player for the page: the current season's stats, else last season's."""
    players, schools = load()
    cur = load_json(DATA / "illinois" / f"stats-{season}.json", {"players": {}})["players"]
    prev = load_json(DATA / "illinois" / f"stats-{season - 1}.json", {"players": {}})["players"]
    out = []
    for p in players:
        rec, shown = cur.get(p["slug"]), season
        if not rec or not (rec.get("hitting") or rec.get("pitching")):
            rec, shown = prev.get(p["slug"]), season - 1
        school = schools.get(p["school"], {})
        profile = None
        for r in (cur.get(p["slug"]), prev.get(p["slug"])):
            # Only a profile at her current school; a transfer's old page links elsewhere.
            if r and r.get("profile_url") and r.get("school") == p["school"]:
                profile = r["profile_url"]
                break
        first_season = p["class"] + 1
        if rec and (rec.get("hitting") or rec.get("pitching")):
            status = f"{shown} season" + (f" at {rec['school']}" if rec.get("school") != p["school"] else "")
        elif first_season >= season:
            status = f"Freshman season starts {first_season}"
        else:
            status = "No college stats yet"
        out.append({**p, "rec": rec if rec and (rec.get("hitting") or rec.get("pitching")) else None,
                    "status": status, "link": profile or school.get("roster_url"),
                    "link_is_profile": bool(profile)})
    return out
