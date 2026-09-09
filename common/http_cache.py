"""Shared disk-cache-then-GET helper used by every live data-source wrapper.

Pulled out because mlb_api's and odds's cache-or-fetch logic were ~80% identical --
NFL's ESPN wrapper reuses this instead of a third copy.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests


def cached_get(url: str, params: dict | None, cache_dir: Path, cache_key: str | None,
                ttl_sec: int = 900, session: requests.Session | None = None,
                on_response=None) -> dict | list:
    """GET url with params, caching the JSON response to <cache_dir>/<cache_key>.json.

    Skips both cache-read and cache-write when cache_key is None. `on_response`, if given,
    is called with the raw requests.Response -- only on an actual network fetch, not a
    cache hit -- for callers that need response headers (e.g. remaining API quota).
    """
    f = None
    if cache_key:
        cache_dir.mkdir(exist_ok=True)
        f = cache_dir / f"{cache_key}.json"
        if f.exists() and (time.time() - f.stat().st_mtime) < ttl_sec:
            return json.loads(f.read_text())
    getter = session.get if session else requests.get
    r = getter(url, params=params or {}, timeout=30)
    r.raise_for_status()
    data = r.json()
    if on_response:
        on_response(r)
    if f:
        f.write_text(json.dumps(data))
    return data
