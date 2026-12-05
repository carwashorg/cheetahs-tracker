"""Small shared helpers."""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .rosters import normalize_name

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CENTRAL = ZoneInfo("America/Chicago")


def load_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path: Path, obj) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str) + "\n")


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", normalize_name(text)).strip("-")


def name_forms(name: str) -> set[str]:
    """'Choi, Karina' / 'Karina Choi' / 'Belle Hummel (Ohio)' -> normalized 'first last' forms."""
    name = re.sub(r"\(.*?\)", "", name)
    forms = set()
    if "," in name:
        last, _, first = name.partition(",")
        forms.add(normalize_name(f"{first} {last}"))
    n = normalize_name(name)
    if n:
        forms.add(n)
        words = n.split()
        if len(words) == 2:
            forms.add(f"{words[1]} {words[0]}")
    return forms


def player_names(player: dict) -> set[str]:
    names = {normalize_name(player["name"])}
    names |= {normalize_name(a) for a in player.get("aliases", [])}
    if player.get("roster_name"):
        names |= name_forms(player["roster_name"])
    return names


def num(value, default=None):
    """'1.234' / '.345' / '12' / '' / None -> float or default."""
    if value is None:
        return default
    s = str(value).strip().replace(",", "")
    if s in ("", "-", "--", "—"):
        return default
    try:
        return float(s)
    except ValueError:
        return default


def ip_to_outs(ip) -> int:
    """Innings pitched '110.2' means 110 and 2/3 innings."""
    v = num(ip, 0.0)
    whole = int(v)
    frac = round((v - whole) * 10)
    return whole * 3 + min(frac, 2)


def outs_to_ip(outs: int) -> str:
    return f"{outs // 3}.{outs % 3}"


def split_pair(value) -> tuple[float | None, float | None]:
    """'46 - 46' or '6-8' -> (46, 46)."""
    if value is None:
        return None, None
    parts = re.split(r"\s*-\s*", str(value).strip(), maxsplit=1)
    if len(parts) != 2:
        return num(value), None
    return num(parts[0]), num(parts[1])


def today_central() -> date:
    return datetime.now(CENTRAL).date()


def current_season(today: date | None = None) -> int:
    """The season the roster and news pages are on now: SEASON if set, else the
    spring that is under way or coming next (August starts the next one)."""
    if os.environ.get("SEASON"):
        return int(os.environ["SEASON"])
    today = today or today_central()
    return today.year if today.month <= 7 else today.year + 1


def expand_season_urls(schools: dict, season: int | None = None) -> dict:
    """Fill {season} / {season_span} in roster and news page URLs (junior-college
    sites put the season in the path, e.g. /sports/sball/2026-27/roster)."""
    s = season or current_season()
    fmt = {"season": s, "season_minus_1": s - 1, "season_span": f"{s - 1}-{str(s)[2:]}"}
    for school in schools.values():
        if isinstance(school.get("roster_url"), str):
            school["roster_url"] = school["roster_url"].format(**fmt)
        if school.get("news_pages"):
            school["news_pages"] = [u.format(**fmt) for u in school["news_pages"]]
    return schools
