"""Static MLB venue reference data: coordinates (for weather), roof
type, and HR park factor. Keyed by MLB Stats API team_id.

Coordinates and roof type are stable facts, low risk of drift. HR park
factor is NOT — Statcast park factors shift as the league's scoring
environment shifts, and Baseball Savant sources them from multi-year
windows, refreshed periodically, not daily. Only 4 values below are
filled in — Coors, Yankee Stadium, Great American, and Oracle Park —
straight from the Venom Analytics data pasted into this conversation.
The other 26 are None on purpose rather than guessed. Pull current
numbers from https://baseballsavant.mlb.com/leaderboard/statcast-park-factors
(free, no key, no official API but a stable page) once and fill in the
table — this isn't a number that needs refreshing more than once a
season.

Two venues are flagged below as recently unstable, worth confirming
before trusting them: the Athletics' temporary home while their Las
Vegas ballpark is built, and the Rays' temporary home while Tropicana
Field is repaired after hurricane damage.
"""

ROOF_OUTDOOR = "outdoor"
ROOF_RETRACTABLE = "retractable"
ROOF_FIXED_DOME = "fixed_dome"

MLB_PARKS = {
    109: {"team": "Diamondbacks", "venue": "Chase Field", "lat": 33.4455, "lon": -112.0667, "roof": ROOF_RETRACTABLE, "park_factor_hr": None},
    144: {"team": "Braves", "venue": "Truist Park", "lat": 33.8908, "lon": -84.4678, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    110: {"team": "Orioles", "venue": "Oriole Park at Camden Yards", "lat": 39.2839, "lon": -76.6217, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    111: {"team": "Red Sox", "venue": "Fenway Park", "lat": 42.3467, "lon": -71.0972, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    112: {"team": "Cubs", "venue": "Wrigley Field", "lat": 41.9484, "lon": -87.6553, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    145: {"team": "White Sox", "venue": "Rate Field", "lat": 41.8299, "lon": -87.6338, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    113: {"team": "Reds", "venue": "Great American Ball Park", "lat": 39.0975, "lon": -84.5074, "roof": ROOF_OUTDOOR, "park_factor_hr": 115},
    114: {"team": "Guardians", "venue": "Progressive Field", "lat": 41.4962, "lon": -81.6852, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    115: {"team": "Rockies", "venue": "Coors Field", "lat": 39.7559, "lon": -104.9942, "roof": ROOF_OUTDOOR, "park_factor_hr": 117},
    116: {"team": "Tigers", "venue": "Comerica Park", "lat": 42.3390, "lon": -83.0485, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    117: {"team": "Astros", "venue": "Daikin Park", "lat": 29.7573, "lon": -95.3555, "roof": ROOF_RETRACTABLE, "park_factor_hr": None},
    118: {"team": "Royals", "venue": "Kauffman Stadium", "lat": 39.0517, "lon": -94.4803, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    108: {"team": "Angels", "venue": "Angel Stadium", "lat": 33.8003, "lon": -117.8827, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    119: {"team": "Dodgers", "venue": "Dodger Stadium", "lat": 34.0739, "lon": -118.2400, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    146: {"team": "Marlins", "venue": "loanDepot park", "lat": 25.7781, "lon": -80.2196, "roof": ROOF_FIXED_DOME, "park_factor_hr": None},
    158: {"team": "Brewers", "venue": "American Family Field", "lat": 43.0280, "lon": -87.9712, "roof": ROOF_RETRACTABLE, "park_factor_hr": None},
    142: {"team": "Twins", "venue": "Target Field", "lat": 44.9817, "lon": -93.2776, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    121: {"team": "Mets", "venue": "Citi Field", "lat": 40.7571, "lon": -73.8458, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    147: {"team": "Yankees", "venue": "Yankee Stadium", "lat": 40.8296, "lon": -73.9262, "roof": ROOF_OUTDOOR, "park_factor_hr": 119},
    133: {"team": "Athletics", "venue": "Sutter Health Park", "lat": 38.5802, "lon": -121.5130, "roof": ROOF_OUTDOOR, "park_factor_hr": None},  # NOTE: temporary home ahead of the Las Vegas move — confirm still current
    143: {"team": "Phillies", "venue": "Citizens Bank Park", "lat": 39.9061, "lon": -75.1665, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    134: {"team": "Pirates", "venue": "PNC Park", "lat": 40.4469, "lon": -80.0057, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    135: {"team": "Padres", "venue": "Petco Park", "lat": 32.7073, "lon": -117.1566, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    137: {"team": "Giants", "venue": "Oracle Park", "lat": 37.7786, "lon": -122.3893, "roof": ROOF_OUTDOOR, "park_factor_hr": 82},
    136: {"team": "Mariners", "venue": "T-Mobile Park", "lat": 47.5914, "lon": -122.3325, "roof": ROOF_RETRACTABLE, "park_factor_hr": None},
    138: {"team": "Cardinals", "venue": "Busch Stadium", "lat": 38.6226, "lon": -90.1928, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
    139: {"team": "Rays", "venue": "George M. Steinbrenner Field", "lat": 27.9803, "lon": -82.5322, "roof": ROOF_OUTDOOR, "park_factor_hr": None},  # NOTE: temporary home while Tropicana Field is repaired — confirm still current
    140: {"team": "Rangers", "venue": "Globe Life Field", "lat": 32.7473, "lon": -97.0842, "roof": ROOF_RETRACTABLE, "park_factor_hr": None},
    141: {"team": "Blue Jays", "venue": "Rogers Centre", "lat": 43.6414, "lon": -79.3894, "roof": ROOF_RETRACTABLE, "park_factor_hr": None},  # outside NWS coverage (Canada) regardless of roof state
    120: {"team": "Nationals", "venue": "Nationals Park", "lat": 38.8730, "lon": -77.0074, "roof": ROOF_OUTDOOR, "park_factor_hr": None},
}
