"""RPI and national rankings.

Order (SPEC 3d):
  1. NCAA official Division I softball RPI (ncaa.com)
  2. WarrenNolan live RPI table (published fallback)
If no RPI for the season is out yet (the NCAA releases it in mid-March), the
panel shows the latest national top-25 poll from ncaa.com instead.
"""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from . import fetch
from .rosters import normalize_name
from .util import num

NCAA_RPI = "https://www.ncaa.com/rankings/softball/d1/ncaa-womens-softball-rpi"
NCAA_POLL = "https://www.ncaa.com/rankings/softball/d1/espncom/usa-softball"
WARREN_RPI = "https://www.warrennolan.com/softball/{season}/rpi-live"
WARREN_SOS = "https://www.warrennolan.com/softball/{season}/sos-rpi"


def _rows(html: str) -> tuple[list[str], list[list[str]], str]:
    soup = BeautifulSoup(html, "html.parser")
    t = soup.find("table")
    if not t:
        return [], [], ""
    trs = t.find_all("tr")
    headers = [c.get_text(" ", strip=True).lower() for c in trs[0].find_all(["th", "td"])]
    rows = [[c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])] for tr in trs[1:]]
    note = ""
    for el in soup.find_all(string=re.compile(r"(through|as of|updated)", re.I)):
        s = " ".join(str(el).split())
        if 10 < len(s) < 120 and re.search(r"\d", s):
            note = s
            break
    return headers, [r for r in rows if len(r) == len(headers)], note


def _team(text: str) -> str:
    # WarrenNolan: 'Oklahoma SEC (0-0)'; polls: 'Texas (25)'
    text = re.sub(r"\(\d+(-\d+)*\)", "", text)
    return " ".join(text.split())


def ncaa_rpi() -> list[dict]:
    page = fetch.get(NCAA_RPI)
    headers, rows, note = _rows(page.text)
    if "rank" not in headers or "school" not in headers:
        raise fetch.FetchError("NCAA RPI table not recognized")
    i = {h: headers.index(h) for h in headers}
    out = [{"rank": int(num(r[i["rank"]], 0)), "team": r[i["school"]], "record": r[i.get("record", 2)],
            "conference": r[i["conf"]] if "conf" in i else ""} for r in rows]
    return out


def warren_rpi(season: int, conferences: list[str]) -> list[dict]:
    page = fetch.get(WARREN_RPI.format(season=season))
    headers, rows, _ = _rows(page.text)
    if "rpi" not in headers or "team" not in headers:
        raise fetch.FetchError("WarrenNolan RPI table not recognized")
    i = {h: headers.index(h) for h in headers}
    out = []
    for r in rows:
        team = _team(r[i["team"]])
        for c in sorted(conferences, key=len, reverse=True):  # strip trailing conference name
            if team.endswith(" " + c):
                team = team[: -len(c) - 1]
                break
        out.append({"rank": int(num(r[i["rpi"]], 0)), "team": team, "record": r[i["record"]],
                    "sos": r[i["sos"]] if "sos" in i else None})
    return out


def poll() -> dict:
    page = fetch.get(NCAA_POLL)
    headers, rows, note = _rows(page.text)
    if "rank" not in headers:
        raise fetch.FetchError("poll table not recognized")
    i = {h: headers.index(h) for h in headers}
    college = i.get("college", 1)
    return {"name": "ESPN.com/USA Softball Top 25", "url": NCAA_POLL, "note": note,
            "teams": [{"rank": int(num(r[i["rank"]], 0)), "team": _team(r[college]),
                       "record": r[i.get("record", 2)]} for r in rows[:25]]}


def _games(record: str) -> int:
    return int(sum(num(x, 0) for x in re.findall(r"\d+", record or "")))


def gather(season: int, tracked: dict[str, dict], conferences: list[str], log: list[str]) -> dict:
    """tracked: {team display name: {"rpi_name":..., "games_played": n}}"""
    table, source, url = None, None, None
    for label, fn, u in (("NCAA", ncaa_rpi, NCAA_RPI),
                         ("WarrenNolan", lambda: warren_rpi(season, conferences), WARREN_RPI.format(season=season))):
        try:
            table, source, url = fn(), label, u
            log.append(f"rpi: using {label} ({len(table)} teams)")
            break
        except fetch.FetchError as exc:
            log.append(f"rpi: {label} failed: {exc}")

    # Is this table for the season being shown? Compare games in the RPI record
    # with games our schedules show for tracked teams.
    released = False
    if table:
        index = {normalize_name(r["team"]): r for r in table}
        diffs = []
        for name, info in tracked.items():
            row = index.get(normalize_name(info["rpi_name"]))
            if row:
                diffs.append(abs(_games(row["record"]) - info["games_played"]))
        released = bool(diffs) and max(diffs) <= 4 and any(info["games_played"] for info in tracked.values())
        if not released:
            log.append("rpi: table does not match this season's games yet; treating RPI as not released")

    sos = {}
    if released:
        try:
            page = fetch.get(WARREN_SOS.format(season=season))
            headers, rows, _ = _rows(page.text)
            if "team" in headers and "sos" in headers:
                ti, si = headers.index("team"), headers.index("sos")
                sos = {normalize_name(_team(r[ti])): r[si] for r in rows}
        except fetch.FetchError as exc:
            log.append(f"rpi: strength of schedule unavailable: {exc}")

    teams = []
    if released:
        index = {normalize_name(r["team"]): r for r in table}
        for name, info in tracked.items():
            row = index.get(normalize_name(info["rpi_name"]))
            s = row.get("sos") if row else None
            if not s:
                s = next((v for k, v in sos.items() if k.startswith(normalize_name(info["rpi_name"]))), None)
            teams.append({"team": name, "rank": row["rank"] if row else None,
                          "record": row["record"] if row else None, "sos": s})
        teams.sort(key=lambda t: t["rank"] or 9999)

    p = None
    try:
        p = poll()
    except fetch.FetchError as exc:
        log.append(f"rpi: poll failed: {exc}")

    return {"released": released, "source": source if released else None, "url": url if released else None,
            "teams": teams, "top25": (table[:25] if released else None), "poll": p,
            "all_ranks": ({normalize_name(r["team"]): r["rank"] for r in table} if released else {})}
