"""Static reference data: NFL team abbreviation normalization and ESPN numeric team IDs.

ESPN's site API keys team rosters/injuries/schedules by its own internal numeric team id
(e.g. Seahawks = 26), not the 2-3 letter abbreviation -- this table was pulled live from
`/apis/site/v2/sports/football/nfl/teams` and hardcoded the same way MLB's ballpark table
is: stable reference data, not worth a live call on every run.

No venue/lat-lon/weather table here (unlike MLB) -- weather wasn't in NFL v1's requested
scope. common.weather still works once one is added later; nothing here blocks that.
"""

CANONICAL = {
    # canonical -> aliases seen across ESPN, The Odds API, older/retired codes
    "ARI": {"ARI"},
    "ATL": {"ATL"},
    "BAL": {"BAL"},
    "BUF": {"BUF"},
    "CAR": {"CAR"},
    "CHI": {"CHI"},
    "CIN": {"CIN"},
    "CLE": {"CLE"},
    "DAL": {"DAL"},
    "DEN": {"DEN"},
    "DET": {"DET"},
    "GB": {"GB", "GNB"},
    "HOU": {"HOU"},
    "IND": {"IND"},
    "JAX": {"JAX", "JAC"},
    "KC": {"KC", "KAN"},
    "LAC": {"LAC", "SD", "SDG"},
    "LAR": {"LAR", "LA", "STL"},
    "LV": {"LV", "OAK", "LVR"},
    "MIA": {"MIA"},
    "MIN": {"MIN"},
    "NE": {"NE", "NWE"},
    "NO": {"NO", "NOR"},
    "NYG": {"NYG"},
    "NYJ": {"NYJ"},
    "PHI": {"PHI"},
    "PIT": {"PIT"},
    "SEA": {"SEA"},
    "SF": {"SF", "SFO"},
    "TB": {"TB", "TAM"},
    "TEN": {"TEN"},
    "WSH": {"WSH", "WAS"},
}
_ALIAS_TO_CANON = {alias: canon for canon, aliases in CANONICAL.items() for alias in aliases}

FULL_NAMES = {
    "ARI": "Cardinals", "ATL": "Falcons", "BAL": "Ravens", "BUF": "Bills", "CAR": "Panthers",
    "CHI": "Bears", "CIN": "Bengals", "CLE": "Browns", "DAL": "Cowboys", "DEN": "Broncos",
    "DET": "Lions", "GB": "Packers", "HOU": "Texans", "IND": "Colts", "JAX": "Jaguars",
    "KC": "Chiefs", "LAC": "Chargers", "LAR": "Rams", "LV": "Raiders", "MIA": "Dolphins",
    "MIN": "Vikings", "NE": "Patriots", "NO": "Saints", "NYG": "Giants", "NYJ": "Jets",
    "PHI": "Eagles", "PIT": "Steelers", "SEA": "Seahawks", "SF": "49ers", "TB": "Buccaneers",
    "TEN": "Titans", "WSH": "Commanders",
}
# Full "City Nickname" (as ESPN / The Odds API return it) -> canonical abbreviation
NAME_TO_ABBR = {
    "Arizona Cardinals": "ARI", "Atlanta Falcons": "ATL", "Baltimore Ravens": "BAL",
    "Buffalo Bills": "BUF", "Carolina Panthers": "CAR", "Chicago Bears": "CHI",
    "Cincinnati Bengals": "CIN", "Cleveland Browns": "CLE", "Dallas Cowboys": "DAL",
    "Denver Broncos": "DEN", "Detroit Lions": "DET", "Green Bay Packers": "GB",
    "Houston Texans": "HOU", "Indianapolis Colts": "IND", "Jacksonville Jaguars": "JAX",
    "Kansas City Chiefs": "KC", "Los Angeles Chargers": "LAC", "Los Angeles Rams": "LAR",
    "Las Vegas Raiders": "LV", "Miami Dolphins": "MIA", "Minnesota Vikings": "MIN",
    "New England Patriots": "NE", "New Orleans Saints": "NO", "New York Giants": "NYG",
    "New York Jets": "NYJ", "Philadelphia Eagles": "PHI", "Pittsburgh Steelers": "PIT",
    "Seattle Seahawks": "SEA", "San Francisco 49ers": "SF", "Tampa Bay Buccaneers": "TB",
    "Tennessee Titans": "TEN", "Washington Commanders": "WSH",
}

# ESPN's internal numeric team id -- required to build roster/injuries/schedule URLs.
# Pulled live from /apis/site/v2/sports/football/nfl/teams (2026 season).
ESPN_TEAM_ID = {
    "ARI": 22, "ATL": 1, "BAL": 33, "BUF": 2, "CAR": 29, "CHI": 3, "CIN": 4, "CLE": 5,
    "DAL": 6, "DEN": 7, "DET": 8, "GB": 9, "HOU": 34, "IND": 11, "JAX": 30, "KC": 12,
    "LAC": 24, "LAR": 14, "LV": 13, "MIA": 15, "MIN": 16, "NE": 17, "NO": 18, "NYG": 19,
    "NYJ": 20, "PHI": 21, "PIT": 23, "SEA": 26, "SF": 25, "TB": 27, "TEN": 10, "WSH": 28,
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
    raise ValueError(f"Unknown NFL team identifier: {value!r}")


def team_display(abbr: str) -> str:
    return FULL_NAMES[norm_team(abbr)]


def espn_id(abbr: str) -> int:
    return ESPN_TEAM_ID[norm_team(abbr)]
