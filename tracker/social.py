"""Official team accounts on X (Twitter), found without any key.

The build never reads X itself: X's API needs a paid key and its pages block
robots. Instead it reads each school's own softball page and keeps the X link
the school publishes there. Only a handle that looks like a softball account
(its name contains "softball" or "soft", or ends in "SB" but not "BSB") is kept, so a general athletics
account is never shown by mistake. A handle in data/schools.json under "x_handle"
always wins over the found one.
"""

from __future__ import annotations

import re

from . import fetch

LINK_RX = re.compile(r"https?://(?:www\.|mobile\.)?(?:twitter|x)\.com/(?:#!/)?@?([A-Za-z0-9_]{2,15})(?=[/?\"'#\s<]|$)", re.I)
SKIP = {"intent", "share", "home", "search", "hashtag", "i", "login", "signup", "tos", "privacy"}
# "softball", or ending in SB (GamecockSB) but not BSB, which is baseball.
SOFTBALL_RX = re.compile(r"softball|(?<![bB])SB$|Soft", re.I)


def handles_in(html: str) -> list[str]:
    seen: list[str] = []
    for h in LINK_RX.findall(html or ""):
        if h.lower() in SKIP or h.lower() in (s.lower() for s in seen):
            continue
        seen.append(h)
    return seen


def find_handle(school: dict, log: list[str], name: str) -> str | None:
    if school.get("x_handle"):
        return school["x_handle"].lstrip("@")
    pages = list(school.get("news_pages") or [])[:1]
    if school.get("schedule_url"):
        pages.append(school["schedule_url"].split("{")[0].rstrip("/"))
    for url in pages:
        try:
            page = fetch.get(url, ttl=7 * 86400)
        except fetch.FetchError as e:
            log.append(f"x account {name}: {url} not read ({e})")
            continue
        sb = [h for h in handles_in(page.text) if SOFTBALL_RX.search(h)]
        if sb:
            log.append(f"x account {name}: @{sb[0]} (linked from {url})")
            return sb[0]
    log.append(f"x account {name}: no softball account linked on the school's pages")
    return None
