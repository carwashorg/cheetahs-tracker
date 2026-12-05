"""Read the data that Nuxt-based athletics sites (Sidearm "nextgen", WMT) embed in
their pages as <script id="__NUXT_DATA__">. The format is "devalue": a flat JSON
array where objects and arrays refer to other entries by index."""

from __future__ import annotations

import json
from typing import Any, Iterator

from bs4 import BeautifulSoup

_SPECIAL = {-1: None, -2: None, -3: float("nan"), -4: float("inf"), -5: float("-inf"), -6: 0}
_WRAPPERS = {"ShallowReactive", "Reactive", "ShallowRef", "Ref", "EmptyRef", "EmptyShallowRef"}


def unflatten(flat: list) -> Any:
    cache: dict[int, Any] = {}

    def hydrate(i: int) -> Any:
        if i in _SPECIAL:
            return _SPECIAL[i]
        if i in cache:
            return cache[i]
        v = flat[i]
        if isinstance(v, list):
            if v and isinstance(v[0], str) and len(v) >= 1 and (
                v[0] in _WRAPPERS or v[0] in ("Set", "Map", "Date", "BigInt", "RegExp", "null")
            ):
                tag = v[0]
                if tag in _WRAPPERS:
                    out = hydrate(v[1]) if len(v) > 1 else None
                elif tag == "Set":
                    out = [hydrate(x) for x in v[1:]]
                elif tag == "Map":
                    out = {str(hydrate(v[k])): hydrate(v[k + 1]) for k in range(1, len(v) - 1, 2)}
                elif tag == "null":
                    out = {str(v[k]): hydrate(v[k + 1]) for k in range(1, len(v) - 1, 2)}
                else:
                    out = v[1] if len(v) > 1 else None
                cache[i] = out
                return out
            out_list: list = []
            cache[i] = out_list
            out_list.extend(hydrate(x) if isinstance(x, int) else x for x in v)
            return out_list
        if isinstance(v, dict):
            out_dict: dict = {}
            cache[i] = out_dict
            for k, x in v.items():
                out_dict[k] = hydrate(x) if isinstance(x, int) else x
            return out_dict
        cache[i] = v
        return v

    return hydrate(0)


def page_data(html: str) -> Any | None:
    soup = BeautifulSoup(html, "html.parser")
    tag = soup.find("script", id="__NUXT_DATA__")
    if not tag or not tag.string:
        return None
    try:
        return unflatten(json.loads(tag.string))
    except (json.JSONDecodeError, RecursionError, IndexError):
        return None


def walk(obj: Any, _seen: set | None = None) -> Iterator[dict]:
    """Every dict inside obj, depth-first (cycle safe)."""
    seen = _seen if _seen is not None else set()
    stack = [obj]
    while stack:
        cur = stack.pop()
        if id(cur) in seen:
            continue
        if isinstance(cur, dict):
            seen.add(id(cur))
            yield cur
            stack.extend(v for v in cur.values() if isinstance(v, (dict, list)))
        elif isinstance(cur, list):
            seen.add(id(cur))
            stack.extend(v for v in cur if isinstance(v, (dict, list)))
