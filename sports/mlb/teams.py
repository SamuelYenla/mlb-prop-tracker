"""Static reference data: MLB team abbreviation normalization and ballpark table.

Abbreviation drift between sources caused real bugs in the original build (Baseball-
Reference says WSN/SDP/TBR/KCR/CHW/SFG/ARI; MLB.com says WSH/SD/TB/KC/CWS/SF/AZ). Every
module normalizes through `norm_team()` so a player is never silently dropped from a game
because two sources spell the same team differently.

Park factors are a coarse -1 / 0 / +1 on home-run friendliness, seeded from what was
verified during the original research (GABP = MLB's #1 HR park in 2026, Coors altitude,
Fenway/Yankee hitter-friendly, Dodger/Oracle/Tropicana pitcher-leaning, Chase Field 0.97
neutral). Review annually -- these drift with humidor/wall changes.
"""

CANONICAL = {
    # canonical -> set of aliases seen across MLB.com, Baseball-Reference, FanGraphs, ESPN, Odds API
    "ARI": {"ARI", "AZ"},
    "ATH": {"ATH", "OAK"},
    "ATL": {"ATL"},
    "BAL": {"BAL"},
    "BOS": {"BOS"},
    "CHC": {"CHC"},
    "CHW": {"CHW", "CWS"},
    "CIN": {"CIN"},
    "CLE": {"CLE"},
    "COL": {"COL"},
    "DET": {"DET"},
    "HOU": {"HOU"},
    "KCR": {"KCR", "KC"},
    "LAA": {"LAA", "ANA"},
    "LAD": {"LAD", "LA"},
    "MIA": {"MIA", "FLA"},
    "MIL": {"MIL"},
    "MIN": {"MIN"},
    "NYM": {"NYM"},
    "NYY": {"NYY"},
    "PHI": {"PHI"},
    "PIT": {"PIT"},
    "SDP": {"SDP", "SD"},
    "SEA": {"SEA"},
    "SFG": {"SFG", "SF"},
    "STL": {"STL"},
    "TBR": {"TBR", "TB", "TAM"},
    "TEX": {"TEX"},
    "TOR": {"TOR"},
    "WSN": {"WSN", "WSH", "WAS"},
}
_ALIAS_TO_CANON = {alias: canon for canon, aliases in CANONICAL.items() for alias in aliases}

FULL_NAMES = {
    "ARI": "Diamondbacks", "ATH": "Athletics", "ATL": "Braves", "BAL": "Orioles", "BOS": "Red Sox",
    "CHC": "Cubs", "CHW": "White Sox", "CIN": "Reds", "CLE": "Guardians", "COL": "Rockies",
    "DET": "Tigers", "HOU": "Astros", "KCR": "Royals", "LAA": "Angels", "LAD": "Dodgers",
    "MIA": "Marlins", "MIL": "Brewers", "MIN": "Twins", "NYM": "Mets", "NYY": "Yankees",
    "PHI": "Phillies", "PIT": "Pirates", "SDP": "Padres", "SEA": "Mariners", "SFG": "Giants",
    "STL": "Cardinals", "TBR": "Rays", "TEX": "Rangers", "TOR": "Blue Jays", "WSN": "Nationals",
}
# Full name (as MLB API / Odds API return it) -> canonical abbreviation
NAME_TO_ABBR = {
    "Arizona Diamondbacks": "ARI", "D-backs": "ARI",  # MLB Stats API's standings endpoint
    # returns this informal nickname instead of "Diamondbacks" -- verified live, real mismatch.
    "Athletics": "ATH", "Oakland Athletics": "ATH", "Atlanta Braves": "ATL",
    "Baltimore Orioles": "BAL", "Boston Red Sox": "BOS", "Chicago Cubs": "CHC", "Chicago White Sox": "CHW",
    "Cincinnati Reds": "CIN", "Cleveland Guardians": "CLE", "Colorado Rockies": "COL", "Detroit Tigers": "DET",
    "Houston Astros": "HOU", "Kansas City Royals": "KCR", "Los Angeles Angels": "LAA",
    "Los Angeles Dodgers": "LAD", "Miami Marlins": "MIA", "Milwaukee Brewers": "MIL", "Minnesota Twins": "MIN",
    "New York Mets": "NYM", "New York Yankees": "NYY", "Philadelphia Phillies": "PHI",
    "Pittsburgh Pirates": "PIT", "San Diego Padres": "SDP", "Seattle Mariners": "SEA",
    "San Francisco Giants": "SFG", "St. Louis Cardinals": "STL", "Tampa Bay Rays": "TBR",
    "Texas Rangers": "TEX", "Toronto Blue Jays": "TOR", "Washington Nationals": "WSN",
}


def norm_team(value: str) -> str:
    """Map any team abbreviation or full name to the canonical 3-letter code. Raises on unknown."""
    if value is None:
        raise ValueError("team value is None")
    v = str(value).strip()
    if v in NAME_TO_ABBR:
        return NAME_TO_ABBR[v]
    up = v.upper()
    if up in _ALIAS_TO_CANON:
        return _ALIAS_TO_CANON[up]
    # last resort: nickname match ("Yankees", "Athletics")
    for abbr, nick in FULL_NAMES.items():
        if v.lower() == nick.lower():
            return abbr
    raise ValueError(f"Unknown team identifier: {value!r}")


def team_display(abbr: str) -> str:
    return FULL_NAMES[norm_team(abbr)]


# lat, lon, roof ("open"/"retractable"/"dome"), coarse HR park factor (-1/0/+1)
BALLPARKS = {
    "ARI": {"name": "Chase Field", "lat": 33.4455, "lon": -112.0667, "roof": "retractable", "hr": 0},
    "ATH": {"name": "Sutter Health Park", "lat": 38.5802, "lon": -121.5136, "roof": "open", "hr": 0},
    "ATL": {"name": "Truist Park", "lat": 33.8908, "lon": -84.4678, "roof": "open", "hr": 0},
    "BAL": {"name": "Oriole Park at Camden Yards", "lat": 39.2838, "lon": -76.6217, "roof": "open", "hr": 0},
    "BOS": {"name": "Fenway Park", "lat": 42.3467, "lon": -71.0972, "roof": "open", "hr": 1},
    "CHC": {"name": "Wrigley Field", "lat": 41.9484, "lon": -87.6553, "roof": "open", "hr": 0},
    "CHW": {"name": "Rate Field", "lat": 41.8299, "lon": -87.6338, "roof": "open", "hr": 0},
    "CIN": {"name": "Great American Ball Park", "lat": 39.0975, "lon": -84.5068, "roof": "open", "hr": 1},
    "CLE": {"name": "Progressive Field", "lat": 41.4962, "lon": -81.6852, "roof": "open", "hr": 0},
    "COL": {"name": "Coors Field", "lat": 39.7559, "lon": -104.9942, "roof": "open", "hr": 1},
    "DET": {"name": "Comerica Park", "lat": 42.3390, "lon": -83.0485, "roof": "open", "hr": -1},
    "HOU": {"name": "Daikin Park", "lat": 29.7573, "lon": -95.3555, "roof": "retractable", "hr": 0},
    "KCR": {"name": "Kauffman Stadium", "lat": 39.0517, "lon": -94.4803, "roof": "open", "hr": -1},
    "LAA": {"name": "Angel Stadium", "lat": 33.8003, "lon": -117.8827, "roof": "open", "hr": 0},
    "LAD": {"name": "Dodger Stadium", "lat": 34.0739, "lon": -118.2400, "roof": "open", "hr": -1},
    "MIA": {"name": "loanDepot park", "lat": 25.7781, "lon": -80.2197, "roof": "retractable", "hr": -1},
    "MIL": {"name": "American Family Field", "lat": 43.0280, "lon": -87.9712, "roof": "retractable", "hr": 0},
    "MIN": {"name": "Target Field", "lat": 44.9817, "lon": -93.2776, "roof": "open", "hr": 0},
    "NYM": {"name": "Citi Field", "lat": 40.7571, "lon": -73.8458, "roof": "open", "hr": -1},
    "NYY": {"name": "Yankee Stadium", "lat": 40.8296, "lon": -73.9262, "roof": "open", "hr": 1},
    "PHI": {"name": "Citizens Bank Park", "lat": 39.9061, "lon": -75.1665, "roof": "open", "hr": 1},
    "PIT": {"name": "PNC Park", "lat": 40.4469, "lon": -80.0057, "roof": "open", "hr": -1},
    "SDP": {"name": "Petco Park", "lat": 32.7076, "lon": -117.1570, "roof": "open", "hr": -1},
    "SEA": {"name": "T-Mobile Park", "lat": 47.5914, "lon": -122.3325, "roof": "retractable", "hr": -1},
    "SFG": {"name": "Oracle Park", "lat": 37.7786, "lon": -122.3893, "roof": "open", "hr": -1},
    "STL": {"name": "Busch Stadium", "lat": 38.6226, "lon": -90.1928, "roof": "open", "hr": -1},
    "TBR": {"name": "Tropicana Field", "lat": 27.7682, "lon": -82.6534, "roof": "dome", "hr": -1},
    "TEX": {"name": "Globe Life Field", "lat": 32.7473, "lon": -97.0842, "roof": "retractable", "hr": 0},
    "TOR": {"name": "Rogers Centre", "lat": 43.6414, "lon": -79.3894, "roof": "retractable", "hr": 0},
    "WSN": {"name": "Nationals Park", "lat": 38.8730, "lon": -77.0074, "roof": "open", "hr": 0},
}

# Approximate compass bearing from home plate toward center field, per park.
# Wind blowing FROM the opposite bearing pushes toward the outfield ("out").
CF_BEARING = {
    "ARI": 20, "ATH": 40, "ATL": 60, "BAL": 30, "BOS": 45, "CHC": 45, "CHW": 40, "CIN": 45,
    "CLE": 0, "COL": 0, "DET": 145, "HOU": 355, "KCR": 40, "LAA": 45, "LAD": 25, "MIA": 55,
    "MIL": 0, "MIN": 90, "NYM": 20, "NYY": 75, "PHI": 15, "PIT": 115, "SDP": 0, "SEA": 45,
    "SFG": 90, "STL": 60, "TBR": 45, "TEX": 20, "TOR": 40, "WSN": 30,
}


def park_for(home_abbr: str) -> dict:
    return BALLPARKS[norm_team(home_abbr)]


def venue_for(home_abbr: str) -> dict:
    """common/weather.py's venue-dict shape: {name, lat, lon, roof, cf_bearing}."""
    abbr = norm_team(home_abbr)
    p = BALLPARKS[abbr]
    return {"name": p["name"], "lat": p["lat"], "lon": p["lon"], "roof": p["roof"],
            "cf_bearing": CF_BEARING.get(abbr)}
