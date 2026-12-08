"""Win odds for upcoming games, from PEAR Ratings (pearatings.com).

PEAR's API needs a key. It is read only from the PEAR_API_KEY environment
variable, which the GitHub workflows fill from the repository secret of the
same name. The key is never written to disk, printed or logged. With no key,
or if PEAR can't be reached, this does nothing and the site simply shows no
odds.

Each run makes one call per division in use (D-I, D-II), about 2 calls, so
the free tier (1,000 calls a month) is plenty. Junior colleges aren't in PEAR.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone

import requests

from .rosters import normalize_name
from .util import DATA, save_json

API = "https://api.pearatings.com/v1"
_RENAME = {"home_wp": "home_win_prob", "team_name": "team"}
# Words that differ between how schools write a name and how PEAR does.
_DROP = {"university", "of", "the", "at"}


def _col(k: str) -> str:
    k = re.sub(r"[^0-9a-z]+", "_", str(k).lower()).strip("_")
    return _RENAME.get(k, k)


def _norm(name: str) -> str:
    words = normalize_name(name or "").split()
    words = ["state" if w == "st" else w for w in words]
    return " ".join(w for w in words if w not in _DROP)


def division(school: dict) -> str | None:
    """PEAR's division for a school, or None for schools PEAR doesn't cover (junior colleges)."""
    d = (school.get("pear_division") or school.get("division") or "NCAA D1").upper().replace("-", "")
    if "NJCAA" in d or "JUCO" in d or "NAIA" in d:
        return None
    if "DIII" in d or "D3" in d:
        return "d3"
    if "DII" in d or "D2" in d:
        return "d2"
    return "d1"


def _names(name: str, school: dict) -> set[str]:
    return {_norm(n) for n in (name, school.get("rpi_name"), school.get("pear_name")) if n}


def _same(a: str, b: str) -> bool:
    a, b = _norm(a), _norm(b)
    return bool(a) and (a == b or a in b or b in a)


def _prob(v) -> float | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if v > 1:  # some PEAR endpoints give 0-100
        v /= 100
    return v if 0 <= v <= 1 else None


def _get(path: str, key: str, season: int) -> list[dict]:
    r = requests.get(f"{API}/{path}", params={"season": season}, timeout=60,
                     headers={"X-API-Key": key, "User-Agent": "cheetahs-tracker"})
    if r.status_code >= 400:
        try:
            detail = str(r.json().get("detail", ""))[:150]
        except ValueError:
            detail = ""
        raise RuntimeError(f"PEAR answered {r.status_code} {detail}".strip())
    rows = r.json().get("games") or []
    return [{_col(k): v for k, v in row.items()} for row in rows if isinstance(row, dict)]


def refresh(sched: dict, schools: dict, season: int, log: list[str]) -> dict | None:
    key = os.environ.get("PEAR_API_KEY", "").strip()
    if not key:
        log.append("win odds: no PEAR key set, skipped (site shows no odds)")
        return None
    by_slug = {s["slug"]: (name, s) for name, s in schools.items() if "slug" in s}
    wanted: dict[str, list[str]] = {}
    for slug in sched.get("teams", {}):
        name, school = by_slug.get(slug, (slug, {}))
        div = division(school)
        if div:
            wanted.setdefault(div, []).append(slug)

    odds: dict[str, dict] = {}
    read_any = False
    for div, slugs in sorted(wanted.items()):
        try:
            rows = _get(f"softball/{div}/schedule", key, season)
        except Exception as e:  # noqa: BLE001  (message never contains the key)
            log.append(f"win odds {div.upper()}: not read ({type(e).__name__}: {str(e)[:150]})")
            continue
        read_any = True
        by_date: dict[str, list[dict]] = {}
        for row in rows:
            by_date.setdefault(str(row.get("date") or "")[:10], []).append(row)
        for slug in slugs:
            name, school = by_slug.get(slug, (slug, {}))
            mine = _names(name, school)
            found = 0
            games = [g for g in sched["teams"][slug].get("games", []) if g.get("status") == "scheduled"]
            # Doubleheaders: pair our games and PEAR's on the same day in order.
            used: set[int] = set()
            per_day: dict[str, int] = {}
            for g in games:
                per_day[g["date"]] = per_day.get(g["date"], 0) + 1
            for g in sorted(games, key=lambda g: (g["date"], g.get("start_utc") or "")):
                day = by_date.get(g["date"], [])
                ours = [(i, r) for i, r in enumerate(day) if i not in used and
                        (_norm(str(r.get("home_team") or "")) in mine or _norm(str(r.get("away_team") or "")) in mine)]
                pick = None
                for i, row in ours:
                    other = row.get("away_team") if _norm(str(row.get("home_team") or "")) in mine else row.get("home_team")
                    if _same(str(other or ""), g["opponent"]):
                        pick = (i, row)
                        break
                # Opponent spelled differently (e.g. "UL Monroe"): fine when it's our only game that day.
                if pick is None and len(ours) == 1 and per_day[g["date"]] == 1:
                    pick = ours[0]
                if pick is None:
                    continue
                i, row = pick
                used.add(i)
                p = _prob(row.get("home_win_prob"))
                if p is not None and _norm(str(row.get("home_team") or "")) not in mine:
                    p = 1 - p
                if p is not None:
                    odds[g["id"]] = {"win_prob": round(p, 3)}
                    found += 1
            log.append(f"win odds {name}: {found} of {len(games)} upcoming games matched")

    if not read_any:
        return None  # keep the last saved odds
    out = {"season": season, "source": "PEAR Ratings", "url": "https://pearatings.com/csoft/d1",
           "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "games": odds}
    save_json(DATA / "odds" / f"{season}.json", out)
    return out
