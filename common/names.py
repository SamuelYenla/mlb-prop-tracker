"""Player-name normalization, shared across every sport.

Accents and suffixes ("Durán" vs "Duran", "García Jr." vs "Garcia") break exact-match
lookups between data sources that spell the same player differently.
"""
from __future__ import annotations

import re
import unicodedata


def norm_name(name: str) -> str:
    """'Luis García Jr.' -> 'luis garcia'; 'Ezequiel Durán' -> 'ezequiel duran'."""
    if not name:
        return ""
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    s = re.sub(r"\b(jr\.?|sr\.?|ii|iii|iv)\b", "", s, flags=re.I)
    s = re.sub(r"[^a-z ]", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()
