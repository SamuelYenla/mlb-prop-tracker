"""Static reference data: NHL team abbreviation normalization and NHL.com's own numeric
team IDs.

Unlike every other sport in this codebase, NHL does NOT use ESPN -- see nhl_api.py's module
docstring for why (cleaner field names, one-call season stats per team, real logo URLs,
verified live). All 32 current franchises and their real abbreviations/full names were pulled
live from `GET https://api-web.nhle.com/v1/standings/now` (2026-09-15); numeric team ids (used
to build schedule/roster/club-stats URLs) were cross-referenced live against
`GET https://api.nhle.com/stats/rest/en/team` (which returns every team ever, including
defunct/relocated franchises -- filtered down to just the 32 current abbreviations here, not
copied wholesale).

No venue/lat-lon/weather table (hockey is indoor -- out of scope even more clearly than NFL's
"not yet" gap).
"""

CANONICAL = {
    # canonical -> aliases seen across NHL.com, The Odds API, older/relocated codes
    "ANA": {"ANA"},
    "BOS": {"BOS"},
    "BUF": {"BUF"},
    "CAR": {"CAR"},
    "CBJ": {"CBJ"},
    "CGY": {"CGY"},
    "CHI": {"CHI"},
    "COL": {"COL"},
    "DAL": {"DAL"},
    "DET": {"DET"},
    "EDM": {"EDM"},
    "FLA": {"FLA"},
    "LAK": {"LAK", "LA"},
    "MIN": {"MIN"},
    "MTL": {"MTL"},
    "NJD": {"NJD", "NJ"},
    "NSH": {"NSH"},
    "NYI": {"NYI"},
    "NYR": {"NYR"},
    "OTT": {"OTT"},
    "PHI": {"PHI"},
    "PIT": {"PIT"},
    "SEA": {"SEA"},
    "SJS": {"SJS", "SJ"},
    "STL": {"STL"},
    "TBL": {"TBL", "TB"},
    "TOR": {"TOR"},
    "UTA": {"UTA"},  # relocated from Arizona (ARI) for the 2024-25 season -- ARI is retired,
    # not aliased here on purpose: an "ARI" reference now means the old franchise, not a
    # live alias for UTA, and treating it as one would silently misattribute historical data.
    "VAN": {"VAN"},
    "VGK": {"VGK", "VEG"},
    "WPG": {"WPG"},
    "WSH": {"WSH"},
}
_ALIAS_TO_CANON = {alias: canon for canon, aliases in CANONICAL.items() for alias in aliases}

# abbr -> nickname, real, pulled live from standings' teamCommonName field.
FULL_NAMES = {
    "ANA": "Ducks", "BOS": "Bruins", "BUF": "Sabres", "CAR": "Hurricanes",
    "CBJ": "Blue Jackets", "CGY": "Flames", "CHI": "Blackhawks", "COL": "Avalanche",
    "DAL": "Stars", "DET": "Red Wings", "EDM": "Oilers", "FLA": "Panthers",
    "LAK": "Kings", "MIN": "Wild", "MTL": "Canadiens", "NJD": "Devils",
    "NSH": "Predators", "NYI": "Islanders", "NYR": "Rangers", "OTT": "Senators",
    "PHI": "Flyers", "PIT": "Penguins", "SEA": "Kraken", "SJS": "Sharks",
    "STL": "Blues", "TBL": "Lightning", "TOR": "Maple Leafs", "UTA": "Mammoth",
    "VAN": "Canucks", "VGK": "Golden Knights", "WPG": "Jets", "WSH": "Capitals",
}
# Full "City Nickname" (as standings' teamName field returns it) -> canonical abbreviation
NAME_TO_ABBR = {
    "Anaheim Ducks": "ANA", "Boston Bruins": "BOS", "Buffalo Sabres": "BUF",
    "Carolina Hurricanes": "CAR", "Columbus Blue Jackets": "CBJ", "Calgary Flames": "CGY",
    "Chicago Blackhawks": "CHI", "Colorado Avalanche": "COL", "Dallas Stars": "DAL",
    "Detroit Red Wings": "DET", "Edmonton Oilers": "EDM", "Florida Panthers": "FLA",
    "Los Angeles Kings": "LAK", "Minnesota Wild": "MIN", "Montréal Canadiens": "MTL",
    "New Jersey Devils": "NJD", "Nashville Predators": "NSH", "New York Islanders": "NYI",
    "New York Rangers": "NYR", "Ottawa Senators": "OTT", "Philadelphia Flyers": "PHI",
    "Pittsburgh Penguins": "PIT", "Seattle Kraken": "SEA", "San Jose Sharks": "SJS",
    "St. Louis Blues": "STL", "Tampa Bay Lightning": "TBL", "Toronto Maple Leafs": "TOR",
    "Utah Mammoth": "UTA", "Vancouver Canucks": "VAN", "Vegas Golden Knights": "VGK",
    "Winnipeg Jets": "WPG", "Washington Capitals": "WSH",
}

# NHL.com's own internal numeric team id -- required to build roster/club-stats/schedule
# URLs (e.g. GET /v1/roster/{abbr}/current works by abbr directly for some endpoints, but
# club-stats/schedule/standings cross-references use this id). Pulled live 2026-09-15 from
# api.nhle.com/stats/rest/en/team, filtered to the 32 current abbreviations above.
NHL_TEAM_ID = {
    "ANA": 24, "BOS": 6, "BUF": 7, "CAR": 12, "CBJ": 29, "CGY": 20, "CHI": 16, "COL": 21,
    "DAL": 25, "DET": 17, "EDM": 22, "FLA": 13, "LAK": 26, "MIN": 30, "MTL": 8, "NJD": 1,
    "NSH": 18, "NYI": 2, "NYR": 3, "OTT": 9, "PHI": 4, "PIT": 5, "SEA": 55, "SJS": 28,
    "STL": 19, "TBL": 14, "TOR": 10, "UTA": 59, "VAN": 23, "VGK": 54, "WPG": 52, "WSH": 15,
}


def norm_team(value: str) -> str:
    """Map any team abbreviation or full name to the canonical code. Raises on unknown."""
    if value is None:
        raise ValueError("team value is None")
    v = str(value).strip()
    if v in NAME_TO_ABBR:
        return NAME_TO_ABBR[v]
    up = v.upper()
    if up in _ALIAS_TO_CANON:
        return _ALIAS_TO_CANON[up]
    for abbr, nick in FULL_NAMES.items():
        if v.lower() == nick.lower():
            return abbr
    raise ValueError(f"Unknown NHL team identifier: {value!r}")


def team_display(abbr: str) -> str:
    return FULL_NAMES[norm_team(abbr)]


def team_id(abbr: str) -> int:
    return NHL_TEAM_ID[norm_team(abbr)]
