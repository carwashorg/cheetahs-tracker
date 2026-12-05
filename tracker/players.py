"""Load the player list merged with roster-check results."""

from __future__ import annotations

from .util import DATA, expand_season_urls, load_json, slugify


def load_players() -> tuple[list[dict], dict]:
    schools = expand_season_urls(load_json(DATA / "schools.json", {}))
    resolved = load_json(DATA / "players.resolved.json", {}).get("players", [])
    by_name = {p["name"]: p for p in resolved}
    players = []
    for p in load_json(DATA / "players.json", []):
        merged = {**by_name.get(p["name"], {}), **p}
        # Values discovered from the roster page win over blanks in players.json
        for k in ("roster_url",):
            if not p.get(k) and by_name.get(p["name"], {}).get(k):
                merged[k] = by_name[p["name"]][k]
        merged["slug"] = slugify(p["name"])
        merged["team"] = schools.get(p["school"], {}).get("slug") or slugify(p["school"])
        players.append(merged)
    return players, schools
