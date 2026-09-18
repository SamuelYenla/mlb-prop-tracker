"""Static reference data: per-league team tables for the Soccer HUB's 14 leagues.

Team lists pulled live 2026-09-04 from
site.api.espn.com/apis/site/v2/sports/soccer/{espn_slug}/teams for every league in
sports/soccer/leagues.LEAGUES (326 team entries total across all 14 -- team counts vary a
lot per league: MLS 30, Bundesliga/Ligue 1/Liga MX/Portugal/Turkey 18, EPL/La Liga/Serie A/
Brazil 20, Championship 24, Leagues Cup/Champions League 36).

Unlike every other sport in this codebase, team abbreviations are NOT globally unique --
they're only guaranteed unique WITHIN one league (norm_team, team_display, espn_id all take
a `league` key alongside the team value). One real within-league collision was found live
and fixed here: Argentina Primera has two teams ESPN both abbreviates "RIV" (River Plate,
the globally known club, id 16; and Independiente Rivadavia, id 9744) -- River Plate keeps
"RIV", Independiente Rivadavia is disambiguated to "INDR" (from ESPN's own
shortDisplayName "Ind. Rivadavia" for that team). No other collisions found in a full scan
of all 14 leagues' abbreviations.

`location` (school-name-equivalent: the team name with any mascot/suffix stripped, e.g.
"Arsenal" for "Arsenal", or "Manchester United" for "Manchester United") is what
sports/soccer/injuries.py's RotoWire parser matches against -- same field/purpose as
sports/cfb/teams.py's SHORT_NAME_TO_ABBR, built from ESPN's own data rather than a guessed
string-stripping convention (the CFB build found that guessing breaks on multi-word mascots
and real collisions -- same reasoning applies here).
"""
from __future__ import annotations

TEAMS = {
    "epl": {
        "ARS": {"display": 'Arsenal', "location": 'Arsenal', "id": 359},
        "AVL": {"display": 'Aston Villa', "location": 'Aston Villa', "id": 362},
        "BHA": {"display": 'Brighton & Hove Albion', "location": 'Brighton & Hove Albion', "id": 331},
        "BOU": {"display": 'AFC Bournemouth', "location": 'AFC Bournemouth', "id": 349},
        "BRE": {"display": 'Brentford', "location": 'Brentford', "id": 337},
        "CHE": {"display": 'Chelsea', "location": 'Chelsea', "id": 363},
        "COV": {"display": 'Coventry City', "location": 'Coventry City', "id": 388},
        "CRY": {"display": 'Crystal Palace', "location": 'Crystal Palace', "id": 384},
        "EVE": {"display": 'Everton', "location": 'Everton', "id": 368},
        "FUL": {"display": 'Fulham', "location": 'Fulham', "id": 370},
        "HUL": {"display": 'Hull City', "location": 'Hull City', "id": 306},
        "IPS": {"display": 'Ipswich Town', "location": 'Ipswich Town', "id": 373},
        "LEE": {"display": 'Leeds United', "location": 'Leeds United', "id": 357},
        "LIV": {"display": 'Liverpool', "location": 'Liverpool', "id": 364},
        "MAN": {"display": 'Manchester United', "location": 'Manchester United', "id": 360},
        "MNC": {"display": 'Manchester City', "location": 'Manchester City', "id": 382},
        "NEW": {"display": 'Newcastle United', "location": 'Newcastle United', "id": 361},
        "NFO": {"display": 'Nottingham Forest', "location": 'Nottingham Forest', "id": 393},
        "SUN": {"display": 'Sunderland', "location": 'Sunderland', "id": 366},
        "TOT": {"display": 'Tottenham Hotspur', "location": 'Tottenham Hotspur', "id": 367},
    },
    "la_liga": {
        "ALA": {"display": 'Alavés', "location": 'Alavés', "id": 96},
        "ATH": {"display": 'Athletic Club', "location": 'Athletic Club', "id": 93},
        "ATM": {"display": 'Atlético Madrid', "location": 'Atlético Madrid', "id": 1068},
        "BAR": {"display": 'Barcelona', "location": 'Barcelona', "id": 83},
        "BET": {"display": 'Real Betis', "location": 'Real Betis', "id": 244},
        "CEL": {"display": 'Celta Vigo', "location": 'Celta Vigo', "id": 85},
        "DEP": {"display": 'Deportivo', "location": 'Deportivo', "id": 90},
        "ELC": {"display": 'Elche', "location": 'Elche', "id": 3751},
        "ESP": {"display": 'Espanyol', "location": 'Espanyol', "id": 88},
        "GET": {"display": 'Getafe', "location": 'Getafe', "id": 2922},
        "LEV": {"display": 'Levante', "location": 'Levante', "id": 1538},
        "MCF": {"display": 'Málaga', "location": 'Málaga', "id": 99},
        "OSA": {"display": 'Osasuna', "location": 'Osasuna', "id": 97},
        "RAC": {"display": 'Racing Santander', "location": 'Racing Santander', "id": 87},
        "RAY": {"display": 'Rayo Vallecano', "location": 'Rayo Vallecano', "id": 101},
        "RMA": {"display": 'Real Madrid', "location": 'Real Madrid', "id": 86},
        "RSO": {"display": 'Real Sociedad', "location": 'Real Sociedad', "id": 89},
        "SEV": {"display": 'Sevilla', "location": 'Sevilla', "id": 243},
        "VAL": {"display": 'Valencia', "location": 'Valencia', "id": 94},
        "VIL": {"display": 'Villarreal', "location": 'Villarreal', "id": 102},
    },
    "ligue_1": {
        "ANG": {"display": 'Angers', "location": 'Angers', "id": 7868},
        "AUX": {"display": 'AJ Auxerre', "location": 'AJ Auxerre', "id": 172},
        "BRE": {"display": 'Brest', "location": 'Brest', "id": 6997},
        "HAC": {"display": 'Le Havre AC', "location": 'Le Havre AC', "id": 3236},
        "LILL": {"display": 'Lille', "location": 'Lille', "id": 166},
        "LOR": {"display": 'Lorient', "location": 'Lorient', "id": 273},
        "LYON": {"display": 'Lyon', "location": 'Lyon', "id": 167},
        "MNS": {"display": 'Le Mans', "location": 'Le Mans', "id": 2697},
        "MON": {"display": 'AS Monaco', "location": 'AS Monaco', "id": 174},
        "NICE": {"display": 'Nice', "location": 'Nice', "id": 2502},
        "OLM": {"display": 'Marseille', "location": 'Marseille', "id": 176},
        "PAR": {"display": 'Paris FC', "location": 'Paris FC', "id": 6851},
        "PSG": {"display": 'Paris Saint-Germain', "location": 'Paris Saint-Germain', "id": 160},
        "RCL": {"display": 'Lens', "location": 'Lens', "id": 175},
        "REN": {"display": 'Stade Rennais', "location": 'Stade Rennais', "id": 169},
        "STR": {"display": 'Strasbourg', "location": 'Strasbourg', "id": 180},
        "TOU": {"display": 'Toulouse', "location": 'Toulouse', "id": 179},
        "TRY": {"display": 'Troyes', "location": 'Troyes', "id": 170},
    },
    "serie_a": {
        "ATA": {"display": 'Atalanta', "location": 'Atalanta', "id": 105},
        "BOL": {"display": 'Bologna', "location": 'Bologna', "id": 107},
        "CAG": {"display": 'Cagliari', "location": 'Cagliari', "id": 2925},
        "COMO": {"display": 'Como', "location": 'Como', "id": 2572},
        "FIO": {"display": 'Fiorentina', "location": 'Fiorentina', "id": 109},
        "FRO": {"display": 'Frosinone', "location": 'Frosinone', "id": 4057},
        "GEN": {"display": 'Genoa', "location": 'Genoa', "id": 3263},
        "INT": {"display": 'Internazionale', "location": 'Internazionale', "id": 110},
        "JUV": {"display": 'Juventus', "location": 'Juventus', "id": 111},
        "LAZ": {"display": 'Lazio', "location": 'Lazio', "id": 112},
        "LEC": {"display": 'Lecce', "location": 'Lecce', "id": 113},
        "MIL": {"display": 'AC Milan', "location": 'AC Milan', "id": 103},
        "MON": {"display": 'Monza', "location": 'Monza', "id": 4007},
        "NAP": {"display": 'Napoli', "location": 'Napoli', "id": 114},
        "PAR": {"display": 'Parma', "location": 'Parma', "id": 115},
        "ROMA": {"display": 'AS Roma', "location": 'AS Roma', "id": 104},
        "SAS": {"display": 'Sassuolo', "location": 'Sassuolo', "id": 3997},
        "TOR": {"display": 'Torino', "location": 'Torino', "id": 239},
        "UDI": {"display": 'Udinese', "location": 'Udinese', "id": 118},
        "VEN": {"display": 'Venezia', "location": 'Venezia', "id": 17530},
    },
    "bundesliga": {
        "B04": {"display": 'Bayer Leverkusen', "location": 'Bayer Leverkusen', "id": 131},
        "BMG": {"display": 'Borussia Mönchengladbach', "location": 'Borussia Mönchengladbach', "id": 268},
        "DOR": {"display": 'Borussia Dortmund', "location": 'Borussia Dortmund', "id": 124},
        "ELV": {"display": 'SV Elversberg', "location": 'SV Elversberg', "id": 10388},
        "FCA": {"display": 'FC Augsburg', "location": 'FC Augsburg', "id": 3841},
        "FCU": {"display": '1. FC Union Berlin', "location": '1. FC Union Berlin', "id": 598},
        "HSV": {"display": 'Hamburg SV', "location": 'Hamburg SV', "id": 127},
        "KOE": {"display": 'FC Cologne', "location": 'FC Cologne', "id": 122},
        "M05": {"display": 'Mainz', "location": 'Mainz', "id": 2950},
        "MUN": {"display": 'Bayern Munich', "location": 'Bayern Munich', "id": 132},
        "RBL": {"display": 'RB Leipzig', "location": 'RB Leipzig', "id": 11420},
        "S04": {"display": 'Schalke 04', "location": 'Schalke 04', "id": 133},
        "SCF": {"display": 'SC Freiburg', "location": 'SC Freiburg', "id": 126},
        "SCP": {"display": 'SC Paderborn 07', "location": 'SC Paderborn 07', "id": 3307},
        "SGE": {"display": 'Eintracht Frankfurt', "location": 'Eintracht Frankfurt', "id": 125},
        "SVW": {"display": 'Werder Bremen', "location": 'Werder Bremen', "id": 137},
        "TSG": {"display": 'TSG Hoffenheim', "location": 'TSG Hoffenheim', "id": 7911},
        "VFB": {"display": 'VfB Stuttgart', "location": 'VfB Stuttgart', "id": 134},
    },
    "mls": {
        "ATL": {"display": 'Atlanta United FC', "location": 'Atlanta United FC', "id": 18418},
        "ATX": {"display": 'Austin FC', "location": 'Austin FC', "id": 20906},
        "CHI": {"display": 'Chicago Fire FC', "location": 'Chicago Fire FC', "id": 182},
        "CIN": {"display": 'FC Cincinnati', "location": 'FC Cincinnati', "id": 18267},
        "CLB": {"display": 'Columbus Crew', "location": 'Columbus Crew', "id": 183},
        "CLT": {"display": 'Charlotte FC', "location": 'Charlotte FC', "id": 21300},
        "COL": {"display": 'Colorado Rapids', "location": 'Colorado Rapids', "id": 184},
        "DAL": {"display": 'FC Dallas', "location": 'FC Dallas', "id": 185},
        "DC": {"display": 'D.C. United', "location": 'D.C. United', "id": 193},
        "HOU": {"display": 'Houston Dynamo FC', "location": 'Houston Dynamo FC', "id": 6077},
        "LA": {"display": 'LA Galaxy', "location": 'LA Galaxy', "id": 187},
        "LAFC": {"display": 'LAFC', "location": 'LAFC', "id": 18966},
        "MIA": {"display": 'Inter Miami CF', "location": 'Inter Miami CF', "id": 20232},
        "MIN": {"display": 'Minnesota United FC', "location": 'Minnesota United FC', "id": 17362},
        "MTL": {"display": 'CF Montréal', "location": 'CF Montréal', "id": 9720},
        "NE": {"display": 'New England Revolution', "location": 'New England Revolution', "id": 189},
        "NSH": {"display": 'Nashville SC', "location": 'Nashville SC', "id": 18986},
        "NYC": {"display": 'New York City FC', "location": 'New York City FC', "id": 17606},
        "ORL": {"display": 'Orlando City SC', "location": 'Orlando City SC', "id": 12011},
        "PHI": {"display": 'Philadelphia Union', "location": 'Philadelphia Union', "id": 10739},
        "POR": {"display": 'Portland Timbers', "location": 'Portland Timbers', "id": 9723},
        "RBNY": {"display": 'Red Bull New York', "location": 'Red Bull New York', "id": 190},
        "RSL": {"display": 'Real Salt Lake', "location": 'Real Salt Lake', "id": 4771},
        "SD": {"display": 'San Diego FC', "location": 'San Diego FC', "id": 22529},
        "SEA": {"display": 'Seattle Sounders FC', "location": 'Seattle Sounders FC', "id": 9726},
        "SJ": {"display": 'San Jose Earthquakes', "location": 'San Jose Earthquakes', "id": 191},
        "SKC": {"display": 'Sporting Kansas City', "location": 'Sporting Kansas City', "id": 186},
        "STL": {"display": 'St. Louis CITY SC', "location": 'St. Louis CITY SC', "id": 21812},
        "TOR": {"display": 'Toronto FC', "location": 'Toronto FC', "id": 7318},
        "VAN": {"display": 'Vancouver Whitecaps', "location": 'Vancouver Whitecaps', "id": 9727},
    },
    "liga_mx": {
        "AME": {"display": 'América', "location": 'América', "id": 227},
        "ASL": {"display": 'Atlético de San Luis', "location": 'Atlético de San Luis', "id": 15720},
        "ATL": {"display": 'Atlante', "location": 'Atlante', "id": 226},
        "ATS": {"display": 'Atlas', "location": 'Atlas', "id": 216},
        "CAZ": {"display": 'Cruz Azul', "location": 'Cruz Azul', "id": 218},
        "GDL": {"display": 'Guadalajara', "location": 'Guadalajara', "id": 219},
        "JUA": {"display": 'FC Juarez', "location": 'FC Juarez', "id": 17851},
        "LEO": {"display": 'León', "location": 'León', "id": 228},
        "MTY": {"display": 'Monterrey', "location": 'Monterrey', "id": 220},
        "NCX": {"display": 'Necaxa', "location": 'Necaxa', "id": 229},
        "PAC": {"display": 'Pachuca', "location": 'Pachuca', "id": 234},
        "PUE": {"display": 'Puebla', "location": 'Puebla', "id": 231},
        "QRO": {"display": 'Querétaro', "location": 'Querétaro', "id": 222},
        "SAN": {"display": 'Santos', "location": 'Santos', "id": 225},
        "TIJ": {"display": 'Tijuana', "location": 'Tijuana', "id": 10125},
        "TOL": {"display": 'Toluca', "location": 'Toluca', "id": 223},
        "UANL": {"display": 'Tigres UANL', "location": 'Tigres UANL', "id": 232},
        "UNAM": {"display": 'Pumas UNAM', "location": 'Pumas UNAM', "id": 233},
    },
    "championship": {
        "BIR": {"display": 'Birmingham City', "location": 'Birmingham City', "id": 392},
        "BLK": {"display": 'Blackburn Rovers', "location": 'Blackburn Rovers', "id": 365},
        "BOL": {"display": 'Bolton Wanderers', "location": 'Bolton Wanderers', "id": 358},
        "BRC": {"display": 'Bristol City', "location": 'Bristol City', "id": 333},
        "BUR": {"display": 'Burnley', "location": 'Burnley', "id": 379},
        "CAR": {"display": 'Cardiff City', "location": 'Cardiff City', "id": 347},
        "CHA": {"display": 'Charlton Athletic', "location": 'Charlton Athletic', "id": 372},
        "DER": {"display": 'Derby County', "location": 'Derby County', "id": 374},
        "LCN": {"display": 'Lincoln City', "location": 'Lincoln City', "id": 314},
        "MID": {"display": 'Middlesbrough', "location": 'Middlesbrough', "id": 369},
        "MIL": {"display": 'Millwall', "location": 'Millwall', "id": 391},
        "NOR": {"display": 'Norwich City', "location": 'Norwich City', "id": 381},
        "PNE": {"display": 'Preston North End', "location": 'Preston North End', "id": 394},
        "POR": {"display": 'Portsmouth', "location": 'Portsmouth', "id": 385},
        "QPR": {"display": 'Queens Park Rangers', "location": 'Queens Park Rangers', "id": 334},
        "SHU": {"display": 'Sheffield United', "location": 'Sheffield United', "id": 398},
        "SOU": {"display": 'Southampton', "location": 'Southampton', "id": 376},
        "STK": {"display": 'Stoke City', "location": 'Stoke City', "id": 336},
        "SWA": {"display": 'Swansea City', "location": 'Swansea City', "id": 318},
        "WAT": {"display": 'Watford', "location": 'Watford', "id": 395},
        "WBA": {"display": 'West Bromwich Albion', "location": 'West Bromwich Albion', "id": 383},
        "WHU": {"display": 'West Ham United', "location": 'West Ham United', "id": 371},
        "WOL": {"display": 'Wolverhampton Wanderers', "location": 'Wolverhampton Wanderers', "id": 380},
        "WXM": {"display": 'Wrexham', "location": 'Wrexham', "id": 352},
    },
    "leagues_cup": {
        "AME": {"display": 'América', "location": 'América', "id": 227},
        "ASL": {"display": 'Atlético de San Luis', "location": 'Atlético de San Luis', "id": 15720},
        "ATL": {"display": 'Atlante', "location": 'Atlante', "id": 226},
        "ATS": {"display": 'Atlas', "location": 'Atlas', "id": 216},
        "ATX": {"display": 'Austin FC', "location": 'Austin FC', "id": 20906},
        "CAZ": {"display": 'Cruz Azul', "location": 'Cruz Azul', "id": 218},
        "CHI": {"display": 'Chicago Fire FC', "location": 'Chicago Fire FC', "id": 182},
        "CIN": {"display": 'FC Cincinnati', "location": 'FC Cincinnati', "id": 18267},
        "CLB": {"display": 'Columbus Crew', "location": 'Columbus Crew', "id": 183},
        "CLT": {"display": 'Charlotte FC', "location": 'Charlotte FC', "id": 21300},
        "DAL": {"display": 'FC Dallas', "location": 'FC Dallas', "id": 185},
        "GDL": {"display": 'Guadalajara', "location": 'Guadalajara', "id": 219},
        "JUA": {"display": 'FC Juarez', "location": 'FC Juarez', "id": 17851},
        "LAFC": {"display": 'LAFC', "location": 'LAFC', "id": 18966},
        "LEO": {"display": 'León', "location": 'León', "id": 228},
        "MIA": {"display": 'Inter Miami CF', "location": 'Inter Miami CF', "id": 20232},
        "MIN": {"display": 'Minnesota United FC', "location": 'Minnesota United FC', "id": 17362},
        "MTY": {"display": 'Monterrey', "location": 'Monterrey', "id": 220},
        "NCX": {"display": 'Necaxa', "location": 'Necaxa', "id": 229},
        "NSH": {"display": 'Nashville SC', "location": 'Nashville SC', "id": 18986},
        "NYC": {"display": 'New York City FC', "location": 'New York City FC', "id": 17606},
        "ORL": {"display": 'Orlando City SC', "location": 'Orlando City SC', "id": 12011},
        "PAC": {"display": 'Pachuca', "location": 'Pachuca', "id": 234},
        "PHI": {"display": 'Philadelphia Union', "location": 'Philadelphia Union', "id": 10739},
        "POR": {"display": 'Portland Timbers', "location": 'Portland Timbers', "id": 9723},
        "PUE": {"display": 'Puebla', "location": 'Puebla', "id": 231},
        "QRO": {"display": 'Querétaro', "location": 'Querétaro', "id": 222},
        "RSL": {"display": 'Real Salt Lake', "location": 'Real Salt Lake', "id": 4771},
        "SAN": {"display": 'Santos', "location": 'Santos', "id": 225},
        "SD": {"display": 'San Diego FC', "location": 'San Diego FC', "id": 22529},
        "SEA": {"display": 'Seattle Sounders FC', "location": 'Seattle Sounders FC', "id": 9726},
        "TIJ": {"display": 'Tijuana', "location": 'Tijuana', "id": 10125},
        "TOL": {"display": 'Toluca', "location": 'Toluca', "id": 223},
        "UANL": {"display": 'Tigres UANL', "location": 'Tigres UANL', "id": 232},
        "UNAM": {"display": 'Pumas UNAM', "location": 'Pumas UNAM', "id": 233},
        "VAN": {"display": 'Vancouver Whitecaps', "location": 'Vancouver Whitecaps', "id": 9727},
    },
    "champions_league": {
        "AEK": {"display": 'AEK Athens', "location": 'AEK Athens', "id": 887},
        "ARS": {"display": 'Arsenal', "location": 'Arsenal', "id": 359},
        "ATM": {"display": 'Atlético Madrid', "location": 'Atlético Madrid', "id": 1068},
        "AVL": {"display": 'Aston Villa', "location": 'Aston Villa', "id": 362},
        "BAR": {"display": 'Barcelona', "location": 'Barcelona', "id": 83},
        "BET": {"display": 'Real Betis', "location": 'Real Betis', "id": 244},
        "BODO": {"display": 'Bodo/Glimt', "location": 'Bodo/Glimt', "id": 2980},
        "BRU": {"display": 'Club Brugge', "location": 'Club Brugge', "id": 570},
        "COMO": {"display": 'Como', "location": 'Como', "id": 2572},
        "DOR": {"display": 'Borussia Dortmund', "location": 'Borussia Dortmund', "id": 124},
        "FCP": {"display": 'FC Porto', "location": 'FC Porto', "id": 437},
        "FEN": {"display": 'Fenerbahce', "location": 'Fenerbahce', "id": 436},
        "FEY": {"display": 'Feyenoord Rotterdam', "location": 'Feyenoord Rotterdam', "id": 142},
        "GAL": {"display": 'Galatasaray', "location": 'Galatasaray', "id": 432},
        "INT": {"display": 'Internazionale', "location": 'Internazionale', "id": 110},
        "LAS": {"display": 'LASK Linz', "location": 'LASK Linz', "id": 4411},
        "LILL": {"display": 'Lille', "location": 'Lille', "id": 166},
        "LIV": {"display": 'Liverpool', "location": 'Liverpool', "id": 364},
        "MAN": {"display": 'Manchester United', "location": 'Manchester United', "id": 360},
        "MNC": {"display": 'Manchester City', "location": 'Manchester City', "id": 382},
        "MUN": {"display": 'Bayern Munich', "location": 'Bayern Munich', "id": 132},
        "NAP": {"display": 'Napoli', "location": 'Napoli', "id": 114},
        "PSG": {"display": 'Paris Saint-Germain', "location": 'Paris Saint-Germain', "id": 160},
        "PSV": {"display": 'PSV Eindhoven', "location": 'PSV Eindhoven', "id": 148},
        "RBL": {"display": 'RB Leipzig', "location": 'RB Leipzig', "id": 11420},
        "RCL": {"display": 'Lens', "location": 'Lens', "id": 175},
        "RMA": {"display": 'Real Madrid', "location": 'Real Madrid', "id": 86},
        "ROMA": {"display": 'AS Roma', "location": 'AS Roma', "id": 104},
        "SAB": {"display": 'Sabah FK', "location": 'Sabah FK', "id": 21922},
        "SCP": {"display": 'Sporting CP', "location": 'Sporting CP', "id": 2250},
        "SHK": {"display": 'Shakhtar Donetsk', "location": 'Shakhtar Donetsk', "id": 493},
        "SLB": {"display": 'Slovan Bratislava', "location": 'Slovan Bratislava', "id": 521},
        "SLP": {"display": 'Slavia Prague', "location": 'Slavia Prague', "id": 494},
        "VFB": {"display": 'VfB Stuttgart', "location": 'VfB Stuttgart', "id": 134},
        "VIK": {"display": 'Viking FK', "location": 'Viking FK', "id": 510},
        "VIL": {"display": 'Villarreal', "location": 'Villarreal', "id": 102},
    },
    "brazil_serie_a": {
        "BAH": {"display": 'Bahia', "location": 'Bahia', "id": 9967},
        "BOT": {"display": 'Botafogo', "location": 'Botafogo', "id": 6086},
        "BRA": {"display": 'Red Bull Bragantino', "location": 'Red Bull Bragantino', "id": 6079},
        "CAM": {"display": 'Atlético-MG', "location": 'Atlético-MG', "id": 7632},
        "CAP": {"display": 'Athletico-PR', "location": 'Athletico Paranaense', "id": 3458},
        "CFC": {"display": 'Coritiba', "location": 'Coritiba', "id": 3456},
        "CHA": {"display": 'Chapecoense', "location": 'Chapecoense', "id": 9318},
        "COR": {"display": 'Corinthians', "location": 'Corinthians', "id": 874},
        "CRU": {"display": 'Cruzeiro', "location": 'Cruzeiro', "id": 2022},
        "FLA": {"display": 'Flamengo', "location": 'Flamengo', "id": 819},
        "FLU": {"display": 'Fluminense', "location": 'Fluminense', "id": 3445},
        "GRE": {"display": 'Grêmio', "location": 'Grêmio', "id": 6273},
        "INT": {"display": 'Internacional', "location": 'Internacional', "id": 1936},
        "MIR": {"display": 'Mirassol', "location": 'Mirassol', "id": 9169},
        "PAL": {"display": 'Palmeiras', "location": 'Palmeiras', "id": 2029},
        "REMO": {"display": 'Remo', "location": 'Remo', "id": 4936},
        "SAN": {"display": 'Santos', "location": 'Santos', "id": 2674},
        "SAO": {"display": 'São Paulo', "location": 'São Paulo', "id": 2026},
        "VAS": {"display": 'Vasco da Gama', "location": 'Vasco da Gama', "id": 3454},
        "VIT": {"display": 'Vitória', "location": 'Vitória', "id": 3457},
    },
    "argentina_primera": {
        "AAE": {"display": 'Estudiantes de Río Cuarto', "location": 'Estudiantes de Río Cuarto', "id": 19685},
        "ALDO": {"display": 'Aldosivi', "location": 'Aldosivi', "id": 9739},
        "ARGJ": {"display": 'Argentinos Juniors', "location": 'Argentinos Juniors', "id": 3},
        "BAN": {"display": 'Banfield', "location": 'Banfield', "id": 235},
        "BAR": {"display": 'Barracas Central', "location": 'Barracas Central', "id": 10060},
        "BEL": {"display": 'Belgrano (Córdoba)', "location": 'Belgrano (Córdoba)', "id": 4},
        "CABJ": {"display": 'Boca Juniors', "location": 'Boca Juniors', "id": 5},
        "CAT": {"display": 'Atlético Tucumán', "location": 'Atlético Tucumán', "id": 9785},
        "CTR": {"display": 'Central Córdoba (Santiago del Estero)', "location": 'Central Córdoba (Santiago del Estero)', "id": 11989},
        "DYJ": {"display": 'Defensa y Justicia', "location": 'Defensa y Justicia', "id": 8950},
        "EST": {"display": 'Estudiantes de La Plata', "location": 'Estudiantes de La Plata', "id": 8},
        "GLP": {"display": 'Gimnasia La Plata', "location": 'Gimnasia La Plata', "id": 9},
        "GMZ": {"display": 'Gimnasia (Mendoza)', "location": 'Gimnasia (Mendoza)', "id": 11972},
        "HUR": {"display": 'Huracán', "location": 'Huracán', "id": 10},
        "IACC": {"display": 'Instituto (Córdoba)', "location": 'Instituto (Córdoba)', "id": 2975},
        "IND": {"display": 'Independiente', "location": 'Independiente', "id": 11},
        "LAN": {"display": 'Lanús', "location": 'Lanús', "id": 12},
        "NOB": {"display": "Newell's Old Boys", "location": "Newell's Old Boys", "id": 14},
        "PLA": {"display": 'Platense', "location": 'Platense', "id": 7764},
        "RAC": {"display": 'Racing Club', "location": 'Racing Club', "id": 15},
        "RIE": {"display": 'Deportivo Riestra', "location": 'Deportivo Riestra', "id": 17702},
        "INDR": {"display": 'Independiente Rivadavia', "location": 'Independiente Rivadavia', "id": 9744},
        "RIV": {"display": 'River Plate', "location": 'River Plate', "id": 16},
        "ROS": {"display": 'Rosario Central', "location": 'Rosario Central', "id": 17},
        "SARM": {"display": 'Sarmiento (Junín)', "location": 'Sarmiento (Junín)', "id": 10158},
        "SLO": {"display": 'San Lorenzo', "location": 'San Lorenzo', "id": 18},
        "TALL": {"display": 'Talleres (Córdoba)', "location": 'Talleres (Córdoba)', "id": 19},
        "TIG": {"display": 'Tigre', "location": 'Tigre', "id": 7767},
        "USF": {"display": 'Unión (Santa Fe)', "location": 'Unión (Santa Fe)', "id": 20},
        "VEL": {"display": 'Vélez Sarsfield', "location": 'Vélez Sarsfield', "id": 21},
    },
    "portugal_primeira": {
        "ACV": {"display": 'Académico de Viseu', "location": 'Académico de Viseu', "id": 21607},
        "ALV": {"display": 'Alverca', "location": 'Alverca', "id": 21613},
        "CDN": {"display": 'C.D. Nacional', "location": 'C.D. Nacional', "id": 3472},
        "CDSC": {"display": 'Santa Clara', "location": 'Santa Clara', "id": 12215},
        "CPAC": {"display": 'Casa Pia', "location": 'Casa Pia', "id": 21581},
        "EPF": {"display": 'Estoril', "location": 'Estoril', "id": 12216},
        "EST": {"display": 'Estrela', "location": 'Estrela', "id": 21610},
        "FCA": {"display": 'Arouca', "location": 'Arouca', "id": 15784},
        "FCF": {"display": 'FC Famalicao', "location": 'FC Famalicao', "id": 12698},
        "FCP": {"display": 'FC Porto', "location": 'FC Porto', "id": 437},
        "GVFC": {"display": 'Gil Vicente', "location": 'Gil Vicente', "id": 3699},
        "MAR": {"display": 'Maritimo', "location": 'Maritimo', "id": 552},
        "MFC": {"display": 'Moreirense', "location": 'Moreirense', "id": 3696},
        "RAFC": {"display": 'Rio Ave', "location": 'Rio Ave', "id": 3822},
        "SCB": {"display": 'Braga', "location": 'Braga', "id": 2994},
        "SCP": {"display": 'Sporting CP', "location": 'Sporting CP', "id": 2250},
        "SLB": {"display": 'Benfica', "location": 'Benfica', "id": 1929},
        "VSC": {"display": 'Vitória de Guimaraes', "location": 'Vitória de Guimaraes', "id": 5309},
    },
    "turkey_super_lig": {
        "ALA": {"display": 'Alanyaspor', "location": 'Alanyaspor', "id": 9078},
        "AMED": {"display": 'Amed SFK', "location": 'Amed SFK', "id": 132335},
        "BES": {"display": 'Besiktas', "location": 'Besiktas', "id": 1895},
        "CAY": {"display": 'Caykur Rizespor', "location": 'Caykur Rizespor', "id": 7656},
        "COR": {"display": 'Çorum FK', "location": 'Çorum FK', "id": 132334},
        "ERZ": {"display": 'Erzurum BB', "location": 'Erzurum BB', "id": 19267},
        "EYU": {"display": 'Eyupspor', "location": 'Eyupspor', "id": 20729},
        "FEN": {"display": 'Fenerbahce', "location": 'Fenerbahce', "id": 436},
        "GAL": {"display": 'Galatasaray', "location": 'Galatasaray', "id": 432},
        "GAZ": {"display": 'Gaziantep FK', "location": 'Gaziantep FK', "id": 20070},
        "GEN": {"display": 'Genclerbirligi', "location": 'Genclerbirligi', "id": 996},
        "GOZ": {"display": 'Goztepe', "location": 'Goztepe', "id": 789},
        "IBFK": {"display": 'Istanbul Basaksehir', "location": 'Istanbul Basaksehir', "id": 7914},
        "KAS": {"display": 'Kasimpasa', "location": 'Kasimpasa', "id": 6870},
        "KNY": {"display": 'Konyaspor', "location": 'Konyaspor', "id": 7648},
        "KOC": {"display": 'Kocaelispor', "location": 'Kocaelispor', "id": 995},
        "SAM": {"display": 'Samsunspor', "location": 'Samsunspor', "id": 11429},
        "TRAB": {"display": 'Trabzonspor', "location": 'Trabzonspor', "id": 997},
    },
    # -- added 2026-09-15, pulled live from the same site.api.espn.com/.../teams endpoint.
    # Two real within-league collisions found and fixed the same way as Argentina
    # Primera's RIV/INDR above: Scotland's "DUN" (Dundee id 261 vs Dundee United id 264 --
    # Dundee keeps it, Dundee United -> "DUNU" from ESPN's own shortDisplayName "Dundee
    # Utd") and Switzerland's "FCL" (FC Luzern id 7640 vs Lausanne-Sport id 11551 -- FC
    # Luzern keeps it, Lausanne-Sport -> "LAU" from its own shortDisplayName "Lausanne
    # Sports"). Israel's Ironi Tiberias is a third real oddity: ESPN's own `abbreviation`
    # field for that team IS the full name "Ironi Tiberias" (not actually abbreviated) --
    # given "TIB" here, matching how every other Israeli club here is coded by its
    # town/suffix rather than the generic "Hapoel"/"Maccabi" prefix (HAD, NET, RAI, ...).
    "eredivisie": {
        "ADO": {"display": 'ADO Den Haag', "location": 'ADO Den Haag', "id": 2726},
        "AJA": {"display": 'Ajax Amsterdam', "location": 'Ajax Amsterdam', "id": 139},
        "AZ": {"display": 'AZ Alkmaar', "location": 'AZ Alkmaar', "id": 140},
        "CAM": {"display": 'SC Cambuur', "location": 'SC Cambuur', "id": 3736},
        "EXC": {"display": 'Excelsior', "location": 'Excelsior', "id": 2566},
        "FEY": {"display": 'Feyenoord Rotterdam', "location": 'Feyenoord Rotterdam', "id": 142},
        "FOR": {"display": 'Fortuna Sittard', "location": 'Fortuna Sittard', "id": 143},
        "GAE": {"display": 'Go Ahead Eagles', "location": 'Go Ahead Eagles', "id": 3706},
        "GRO": {"display": 'FC Groningen', "location": 'FC Groningen', "id": 145},
        "HEE": {"display": 'Heerenveen', "location": 'Heerenveen', "id": 146},
        "NEC": {"display": 'NEC Nijmegen', "location": 'NEC Nijmegen', "id": 147},
        "PEC": {"display": 'PEC Zwolle', "location": 'PEC Zwolle', "id": 2565},
        "PSV": {"display": 'PSV Eindhoven', "location": 'PSV Eindhoven', "id": 148},
        "SPA": {"display": 'Sparta Rotterdam', "location": 'Sparta Rotterdam', "id": 151},
        "TEL": {"display": 'Telstar', "location": 'Telstar', "id": 3735},
        "TWE": {"display": 'FC Twente', "location": 'FC Twente', "id": 152},
        "UTR": {"display": 'FC Utrecht', "location": 'FC Utrecht', "id": 153},
        "WIL": {"display": 'Willem II', "location": 'Willem II', "id": 156},
    },
    "switzerland_super_league": {
        "FCB": {"display": 'FC Basel', "location": 'FC Basel', "id": 989},
        "FCL": {"display": 'FC Luzern', "location": 'FC Luzern', "id": 7640},
        "LAU": {"display": 'Lausanne Sports', "location": 'Lausanne Sports', "id": 11551},
        "FCSG": {"display": 'St. Gallen', "location": 'St. Gallen', "id": 557},
        "GCZ": {"display": 'Grasshoppers', "location": 'Grasshoppers', "id": 492},
        "LUG": {"display": 'FC Lugano', "location": 'FC Lugano', "id": 7672},
        "SER": {"display": 'Servette', "location": 'Servette', "id": 20032},
        "SION": {"display": 'FC Sion', "location": 'FC Sion', "id": 3076},
        "THUN": {"display": 'FC Thun', "location": 'FC Thun', "id": 3024},
        "WNT": {"display": 'Winterthur', "location": 'Winterthur', "id": 20996},
        "YB": {"display": 'Young Boys', "location": 'Young Boys', "id": 2722},
        "ZUR": {"display": 'FC Zürich', "location": 'FC Zürich', "id": 3019},
    },
    "scotland_premiership": {
        "ABE": {"display": 'Aberdeen', "location": 'Aberdeen', "id": 263},
        "CEL": {"display": 'Celtic', "location": 'Celtic', "id": 256},
        "DUN": {"display": 'Dundee', "location": 'Dundee', "id": 261},
        "DUNU": {"display": 'Dundee United', "location": 'Dundee United', "id": 264},
        "FALK": {"display": 'Falkirk', "location": 'Falkirk', "id": 254},
        "HIBS": {"display": 'Hibernian', "location": 'Hibernian', "id": 258},
        "HOM": {"display": 'Heart of Midlothian', "location": 'Heart of Midlothian', "id": 262},
        "KIL": {"display": 'Kilmarnock', "location": 'Kilmarnock', "id": 260},
        "MOT": {"display": 'Motherwell', "location": 'Motherwell', "id": 266},
        "RAN": {"display": 'Rangers', "location": 'Rangers', "id": 257},
        "STJ": {"display": 'St Johnstone', "location": 'St Johnstone', "id": 267},
        "STM": {"display": 'St Mirren', "location": 'St Mirren', "id": 250},
    },
    "israel_premier_league": {
        "BJE": {"display": 'Beitar Jerusalem', "location": 'Beitar Jerusalem', "id": 5218},
        "BSA": {"display": 'Bnei Sakhnin', "location": 'Bnei Sakhnin', "id": 8329},
        "HAD": {"display": 'Hapoel Hadera', "location": 'Hapoel Hadera', "id": 19255},
        "HAH": {"display": 'Hapoel Haifa', "location": 'Hapoel Haifa', "id": 9577},
        "HAI": {"display": 'Maccabi Haifa', "location": 'Maccabi Haifa', "id": 611},
        "HBE": {"display": "Hapoel Be'er", "location": "Hapoel Be'er", "id": 13083},
        "HHA": {"display": 'Hapoel Kiryat Shmona', "location": 'Hapoel Kiryat Shmona', "id": 8327},
        "HJE": {"display": 'Hapoel Jerusalem', "location": 'Hapoel Jerusalem', "id": 20970},
        "TIB": {"display": 'Ironi Tiberias', "location": 'Ironi Tiberias', "id": 22311},
        "MOS": {"display": 'Moadon Sport Ashdod', "location": 'Moadon Sport Ashdod', "id": 5269},
        "MPT": {"display": 'Maccabi Petah-Tikva', "location": 'Maccabi Petah-Tikva', "id": 2983},
        "MTA": {"display": 'Maccabi Tel-Aviv', "location": 'Maccabi Tel-Aviv', "id": 524},
        "NET": {"display": 'Maccabi Netanya', "location": 'Maccabi Netanya', "id": 5945},
        "RAI": {"display": 'Maccabi Raina', "location": 'Maccabi Raina', "id": 21517},
    },
    "england_league_one": {
        "BAR": {"display": 'Barnsley', "location": 'Barnsley', "id": 397},
        "BLP": {"display": 'Blackpool', "location": 'Blackpool', "id": 346},
        "BRD": {"display": 'Bradford City', "location": 'Bradford City', "id": 387},
        "BRO": {"display": 'Bromley', "location": 'Bromley', "id": 3129},
        "BRT": {"display": 'Burton Albion', "location": 'Burton Albion', "id": 2567},
        "CAM": {"display": 'Cambridge United', "location": 'Cambridge United', "id": 351},
        "DON": {"display": 'Doncaster Rovers', "location": 'Doncaster Rovers', "id": 279},
        "HUD": {"display": 'Huddersfield Town', "location": 'Huddersfield Town', "id": 335},
        "LEI": {"display": 'Leicester City', "location": 'Leicester City', "id": 375},
        "LEY": {"display": 'Leyton Orient', "location": 'Leyton Orient', "id": 309},
        "LTN": {"display": 'Luton Town', "location": 'Luton Town', "id": 301},
        "MKD": {"display": 'Milton Keynes Dons', "location": 'Milton Keynes Dons', "id": 390},
        "MNF": {"display": 'Mansfield Town', "location": 'Mansfield Town', "id": 304},
        "NCO": {"display": 'Notts County', "location": 'Notts County', "id": 340},
        "OXF": {"display": 'Oxford United', "location": 'Oxford United', "id": 311},
        "PET": {"display": 'Peterborough United', "location": 'Peterborough United', "id": 342},
        "PLY": {"display": 'Plymouth Argyle', "location": 'Plymouth Argyle', "id": 307},
        "REA": {"display": 'Reading', "location": 'Reading', "id": 338},
        "SHW": {"display": 'Sheffield Wednesday', "location": 'Sheffield Wednesday', "id": 399},
        "STE": {"display": 'Stevenage', "location": 'Stevenage', "id": 285},
        "STO": {"display": 'Stockport County', "location": 'Stockport County', "id": 400},
        "WGA": {"display": 'Wigan Athletic', "location": 'Wigan Athletic', "id": 350},
        "WIM": {"display": 'AFC Wimbledon', "location": 'AFC Wimbledon', "id": 3802},
        "WYC": {"display": 'Wycombe Wanderers', "location": 'Wycombe Wanderers', "id": 344},
    },
    "england_league_two": {
        "ACC": {"display": 'Accrington Stanley', "location": 'Accrington Stanley', "id": 2731},
        "BAR": {"display": 'Barnet', "location": 'Barnet', "id": 280},
        "BRI": {"display": 'Bristol Rovers', "location": 'Bristol Rovers', "id": 308},
        "CAX": {"display": 'Crewe Alexandra', "location": 'Crewe Alexandra', "id": 396},
        "CHES": {"display": 'Chesterfield', "location": 'Chesterfield', "id": 343},
        "CHL": {"display": 'Cheltenham Town', "location": 'Cheltenham Town', "id": 320},
        "COL": {"display": 'Colchester United', "location": 'Colchester United', "id": 339},
        "CRA": {"display": 'Crawley Town', "location": 'Crawley Town', "id": 2594},
        "EXE": {"display": 'Exeter City', "location": 'Exeter City', "id": 324},
        "FLE": {"display": 'Fleetwood Town', "location": 'Fleetwood Town', "id": 3891},
        "GIL": {"display": 'Gillingham', "location": 'Gillingham', "id": 389},
        "GRI": {"display": 'Grimsby Town', "location": 'Grimsby Town', "id": 386},
        "NEW": {"display": 'Newport County', "location": 'Newport County', "id": 635},
        "NHT": {"display": 'Northampton Town', "location": 'Northampton Town', "id": 353},
        "OLD": {"display": 'Oldham Athletic', "location": 'Oldham Athletic', "id": 332},
        "PTV": {"display": 'Port Vale', "location": 'Port Vale', "id": 348},
        "RCH": {"display": 'Rochdale', "location": 'Rochdale', "id": 303},
        "ROT": {"display": 'Rotherham United', "location": 'Rotherham United', "id": 402},
        "SAL": {"display": 'Salford City', "location": 'Salford City', "id": 4703},
        "SHR": {"display": 'Shrewsbury Town', "location": 'Shrewsbury Town', "id": 302},
        "SWI": {"display": 'Swindon Town', "location": 'Swindon Town', "id": 341},
        "TRN": {"display": 'Tranmere Rovers', "location": 'Tranmere Rovers', "id": 345},
        "WAL": {"display": 'Walsall', "location": 'Walsall', "id": 401},
        "YORK": {"display": 'York City', "location": 'York City', "id": 315},
    },
}

# The Odds API's team names diverge from ESPN's far more here than for any other sport in
# this codebase -- verified live by diffing every Odds API event team name against this
# table for 3 leagues (EPL, Liga MX, Turkey Super Lig): EPL had 2 mismatches, Liga MX 6,
# Turkey 9 (half the league). A normalized-matching fallback (_normalize below: strip
# accents, "&"->"and", common club-suffix tokens) resolved most of them automatically
# (EPL 2/2, Liga MX 4/6, Turkey 5/9) -- the rest are real naming-convention differences
# (sponsor-name prefixes, historical club names) verified individually, same diligence as
# MLB's "D-backs" and CFB's "App State" aliases, just far more of them given 14 leagues'
# worth of non-English club names. Given the scale (326 teams), an exhaustive
# individually-verified alias table the way MLB/NFL/CFB have isn't practical -- the
# normalization fallback is the primary mechanism; ODDS_API_ALIASES below covers the
# specific real mismatches found. A genuinely new mismatch not covered by either raises
# a clear error rather than silently misassigning a team -- never guess.
ODDS_API_ALIASES = {
    ("liga_mx", "Pumas"): "UNAM",
    ("liga_mx", "Tigres"): "UANL",
    ("liga_mx", "Santos Laguna"): "SAN",
    ("liga_mx", "Atlético San Luis"): "ASL",
    ("turkey_super_lig", "Basaksehir"): "IBFK",
    ("turkey_super_lig", "Amed SK"): "AMED",
    ("turkey_super_lig", "Gazişehir Gaziantep"): "GAZ",  # club's name before a rebrand
    ("turkey_super_lig", "Torku Konyaspor"): "KNY",  # "Torku" is a sponsor-name prefix
    ("la_liga", "Real Racing Club de Santander"): "RAC",
    ("la_liga", "CA Osasuna"): "OSA",
    ("la_liga", "Athletic Bilbao"): "ATH",
    ("la_liga", "Deportivo La Coruña"): "DEP",
    ("ligue_1", "RC Lens"): "RCL",
    ("ligue_1", "Paris Saint Germain"): "PSG",
    ("ligue_1", "Rennes"): "REN",
    ("ligue_1", "Auxerre"): "AUX",
    ("serie_a", "Inter Milan"): "INT",
    ("serie_a", "Atalanta BC"): "ATA",
    ("bundesliga", "Union Berlin"): "FCU",
    ("bundesliga", "FSV Mainz 05"): "M05",
    ("bundesliga", "Elversberg"): "ELV",
    ("bundesliga", "1. FC Köln"): "KOE",  # ESPN uses the English "FC Cologne"
    ("bundesliga", "SC Paderborn"): "SCP",
    ("bundesliga", "Hamburger SV"): "HSV",
    ("mls", "Los Angeles FC"): "LAFC",
    ("mls", "New York Red Bulls"): "RBNY",
    ("champions_league", "Bodø/Glimt"): "BODO",
    ("champions_league", "Sporting Lisbon"): "SCP",
    ("champions_league", "Inter Milan"): "INT",
    ("champions_league", "RC Lens"): "RCL",
    ("champions_league", "Feyenoord"): "FEY",
    ("champions_league", "Slavia Praha"): "SLP",  # ESPN uses the English "Slavia Prague"
    ("champions_league", "Paris Saint Germain"): "PSG",
    ("champions_league", "LASK"): "LAS",
    ("brazil_serie_a", "Atletico Mineiro"): "CAM",
    ("brazil_serie_a", "Bragantino-SP"): "BRA",
    ("brazil_serie_a", "Atletico Paranaense"): "CAP",
    # "Estudiantes" alone is genuinely ambiguous with AAE (Estudiantes de Río Cuarto), a
    # much smaller club conventionally always referred to WITH its city qualifier for
    # exactly this reason -- mapping the bare name to the far more prominent La Plata club
    # matches real-world usage, not a coin flip.
    ("argentina_primera", "Estudiantes"): "EST",
    ("argentina_primera", "Belgrano de Cordoba"): "BEL",
    ("argentina_primera", "Sarmiento de Junin"): "SARM",
    ("argentina_primera", "Aldosivi Mar del Plata"): "ALDO",
    ("argentina_primera", "Velez Sarsfield BA"): "VEL",
    ("argentina_primera", "Atlético Huracán"): "HUR",
    ("argentina_primera", "CA Tigre BA"): "TIG",
    ("argentina_primera", "Instituto de Córdoba"): "IACC",
    ("argentina_primera", "Central Córdoba"): "CTR",
    ("argentina_primera", "Talleres"): "TALL",
    ("portugal_primeira", "Nacional"): "CDN",
    ("portugal_primeira", "Sporting Lisbon"): "SCP",
    ("portugal_primeira", "CS Maritimo"): "MAR",
    ("portugal_primeira", "Vitória SC"): "VSC",
}


# RotoWire's soccer injury feed (sports/soccer/injuries.py) uses its own team-name spelling,
# independently mismatched from both ESPN's `location`/`display` fields AND the Odds API's
# names above -- verified live 2026-09-04 against a real feed sample. Same alias-table
# pattern as ODDS_API_ALIASES, kept separate since the two sources' naming quirks don't
# overlap (e.g. RotoWire spells out "Los Angeles Galaxy" where ESPN's location is the already-
# abbreviated "LA Galaxy" -- an expansion _normalize()'s accent/suffix-stripping can't catch).
ROTOWIRE_ALIASES = {
    ("mls", "Los Angeles Galaxy"): "LA",
    ("la_liga", "Deportivo Alaves"): "ALA",
    ("bundesliga", "Mönchengladbach"): "BMG",  # ESPN's full name keeps the "Borussia" prefix
}


def _normalize(s: str) -> str:
    """Strip accents, normalize '&', drop common club-suffix tokens, lowercase. Used only
    as a fallback match, never to silently pick between multiple candidates."""
    import re
    import unicodedata
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.replace("&", "and")
    s = re.sub(r"\b(FC|CF|SK|AFC|AC|CD|SC|SD|UD|JK)\b", "", s, flags=re.IGNORECASE)
    s = re.sub(r"[^a-zA-Z0-9 ]", "", s)
    return re.sub(r"\s+", " ", s).strip().lower()


# Open-field cup/continental competitions (added 2026-09-15) -- their entrants genuinely
# change every season/cycle (EFL Cup alone draws from 92 possible English-pyramid clubs),
# unlike a closed ~12-24 club domestic league, so by explicit user choice these get NO
# hardcoded TEAMS entry at all. Instead ensure_teams_loaded() below fetches and caches their
# current entrants live from ESPN the first time each is touched -- lazily per CLI/webapp
# call for run_checklist.py/check_setup.py (always current, zero staleness), and once at
# process start for webapp.py (which calls ensure_all_dynamic_teams_loaded() itself, since
# its team-checkbox UI is built once at import time -- see webapp.py). Never add one of
# these to the TEAMS literal above -- that would silently go stale exactly the way a fixed
# league's manually-curated table would, defeating the reason this set exists.
DYNAMIC_LEAGUES = {
    "efl_cup", "coppa_italia", "copa_libertadores", "copa_sudamericana", "europa_league",
}


def _dedupe_dynamic_teams(raw_rows: list[dict]) -> dict[str, dict]:
    """raw_rows: [{"abbreviation", "display", "location", "id", "short"}] straight from
    espn_api.get_teams(). Builds the same {abbr: {display, location, id}} shape every
    static TEAMS[league] entry uses, resolving collisions the same deterministic way the
    manually-fixed ones above were (Argentina's RIV/INDR, Scotland's DUN/DUNU, Switzerland's
    FCL/LAU): fall back to a code derived from ESPN's own shortDisplayName, then -- only if
    that ALSO collides -- append the team's own numeric id. Never a silent overwrite; a
    dynamic league's much larger, less-reviewed rosters (EFL Cup: 92) make a real collision
    more likely here than in any hand-checked static table.
    """
    import re

    def _derive_from_short(short: str) -> str:
        # Same convention as Argentina Primera's manually-chosen "INDR" (from "Ind.
        # Rivadavia"): first 3 letters of the first word + first letter of the second, if
        # there is one -- else just the first 4 letters of the one word. Applied
        # programmatically here since a dynamic league's roster isn't hand-reviewed.
        words = re.sub(r"[^A-Za-z0-9 ]", "", short).split()
        if len(words) >= 2:
            candidate = words[0][:3] + words[1][0]
        else:
            candidate = short
        return re.sub(r"[^A-Z0-9]", "", candidate.upper())[:4]

    out: dict[str, dict] = {}
    for row in raw_rows:
        abbr = row["abbreviation"] or _derive_from_short(row["short"])
        candidate = abbr
        if candidate in out:
            candidate = _derive_from_short(row["short"]) or abbr
        if candidate in out or not candidate:
            candidate = f"{abbr}{row['id']}"
        out[candidate] = row
    return {a: {"display": r["display"], "location": r["location"], "id": r["id"]} for a, r in out.items()}


def load_dynamic_teams(league: str) -> dict[str, dict]:
    """Live ESPN fetch for one of DYNAMIC_LEAGUES -- does the actual network call.
    Deferred import to avoid a circular import (espn_api.py imports espn_id from this
    module); safe here since it only runs long after both modules have finished loading."""
    from . import espn_api

    raw_rows = espn_api.get_teams(league)
    return _dedupe_dynamic_teams(raw_rows)


def ensure_teams_loaded(league: str) -> None:
    """No-op for a static league, or a dynamic one already populated this run. For an
    unpopulated dynamic league, fetches and caches it into TEAMS. Swallows fetch failures
    (network hiccup, ESPN hiccup) rather than crashing -- same soft-fail posture as
    webapp.py's own logo-map try/except -- leaving that league's TEAMS entry absent so the
    next call (CLI run, webapp request) gets a fresh chance instead of a cached failure."""
    if league not in DYNAMIC_LEAGUES or league in TEAMS:
        return
    try:
        TEAMS[league] = load_dynamic_teams(league)
    except Exception:
        pass


def ensure_all_dynamic_teams_loaded() -> None:
    """Populate every DYNAMIC_LEAGUES entry now, once -- what webapp.py calls at its own
    module-load time, since its team-checkbox UI (SPORTS["soccer"]["team_choices"]) is built
    once from a TEAMS snapshot at import time, not freshly per request. A restart of the
    webapp is what refreshes these 5 leagues' rosters, matching the app's own existing
    "restart to pick up changes" workflow."""
    for league in DYNAMIC_LEAGUES:
        ensure_teams_loaded(league)


def norm_team(value: str, league: str) -> str:
    """Map any team abbreviation or full display name, WITHIN one league, to the canonical
    abbreviation. Raises on unknown (e.g. a team from a different competition/division
    appearing in a cross-competition fixture -- out of this module's scope, not a bug)."""
    if value is None:
        raise ValueError("team value is None")
    ensure_teams_loaded(league)
    teams = TEAMS.get(league)
    if teams is None:
        raise ValueError(f"Unknown league: {league!r}")
    v = str(value).strip()
    if v in teams:
        return v
    up = v.upper()
    if up in teams:
        return up
    alias = ODDS_API_ALIASES.get((league, v))
    if alias:
        return alias
    for abbr, t in teams.items():
        if v.lower() == t["display"].lower() or v.lower() == t["location"].lower():
            return abbr
    nv = _normalize(v)
    matches = [abbr for abbr, t in teams.items()
               if _normalize(t["display"]) == nv or _normalize(t["location"]) == nv]
    if len(matches) == 1:
        return matches[0]
    raise ValueError(f"Unknown team identifier {value!r} for league {league!r}")


def team_display(abbr: str, league: str) -> str:
    return TEAMS[league][norm_team(abbr, league)]["display"]


def espn_id(abbr: str, league: str) -> int:
    return TEAMS[league][norm_team(abbr, league)]["id"]


def norm_short_name(value: str, league: str) -> str | None:
    """Map a bare team name (RotoWire's soccer feed shows team names as plain text, e.g.
    "Marseille", not a full display name or a hyperlinked slug) to the canonical
    abbreviation for ONE league. Returns None (not a raise) on a miss -- RotoWire's feed
    spans far more leagues/divisions than this module covers; a miss just means "not in
    this league," which callers should treat as a skip, not an error."""
    if value is None:
        return None
    ensure_teams_loaded(league)
    teams = TEAMS.get(league)
    if not teams:
        return None
    v = value.strip()
    for abbr, t in teams.items():
        if v == t["location"] or v == t["display"]:
            return abbr
    alias = ROTOWIRE_ALIASES.get((league, v))
    if alias:
        return alias
    nv = _normalize(v)
    matches = [abbr for abbr, t in teams.items()
               if _normalize(t["display"]) == nv or _normalize(t["location"]) == nv]
    if len(matches) == 1:
        return matches[0]
    return None
