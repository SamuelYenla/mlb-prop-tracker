"""The 25 leagues in this build's Soccer HUB -- one static registry, not 25 separate sport
packages (25 near-identical packages would be enormous duplication; a single sports/soccer/
package parameterized by `league` throughout is the right fit -- confirmed by reading the
existing sports/<sport>/ pattern before proposing this).

Every ESPN slug below was verified live against
site.api.espn.com/apis/site/v2/sports/soccer/{espn_slug}/teams (all returned real,
correctly-named league data with a real team count) -- the original 14 on 2026-09-04, the
11 added 2026-09-15. `espn_slug` "Leagues Cup" (concacaf.leagues.cup) is a nonstandard slug
found by trial, not a documented one -- most likely to drift if ESPN reorganizes their
soccer paths.

**Two requested competitions are NOT in this registry, on purpose** -- Egyptian Premier
League and Superettan (Sweden's 2nd tier). Verified live 2026-09-15: Egypt has no ESPN slug
at all (every plausible variant 404s, and it's absent from ESPN's own 218-competition core
catalog at sports.core.api.espn.com/v2/sports/soccer/leagues); Superettan resolves a league
*name* (`swe.2` returns "Swedish SuperEttan") but zero teams and zero events, including for
past dates -- effectively dead on ESPN's end. Since ESPN is the only schedule/roster/stats
source this app uses for soccer (no fallback), neither can be wired up without a genuinely
new data integration -- a bigger piece of work than adding a registry entry, deferred by
explicit user choice rather than faked with a broken entry.

**Five of the 11 new leagues are open-field cup/continental competitions, not fixed-roster
domestic leagues** -- EFL Cup (92 possible entrants across the English pyramid), Coppa
Italia (46), Copa Libertadores (46), Copa Sudamericana (56), UEFA Europa League (36). Unlike
a ~12-24 club closed league, their fields genuinely change every season/cycle, so (by
explicit user choice) they get NO hardcoded entry in sports/soccer/teams.TEAMS at all --
`sports/soccer/teams.py`'s `DYNAMIC_LEAGUES` fetches and caches their current entrants live
from ESPN instead (lazily per CLI run; once per webapp process start). See that module's
docstring for the mechanism. `odds_sport_key` below is None for all 11 new leagues, domestic
and dynamic alike -- no ODDS_API_KEY was available in this environment to verify The Odds
API's coverage live, and this project's own convention (see the Leagues Cup precedent) is to
record an honest None rather than guess a sport-key string. Verify live once a key exists,
the same way every other entry here was verified, before trusting these for `--odds`.

`odds_sport_key` is None for Leagues Cup: verified live that The Odds API's full sports list
has direct keys for the other 13 original leagues but no Leagues Cup entry at all. Leagues
Cup still gets full ESPN-sourced coverage (schedule/roster/stats/injury gate) -- it just
never gets --odds data. Callers must handle a None odds_sport_key explicitly (skip odds
pulls, don't crash) rather than assume every league has one.
"""
from __future__ import annotations

LEAGUES = {
    "epl": {"label": "EPL", "espn_slug": "eng.1", "odds_sport_key": "soccer_epl"},
    "la_liga": {"label": "La Liga", "espn_slug": "esp.1", "odds_sport_key": "soccer_spain_la_liga"},
    "ligue_1": {"label": "Ligue 1", "espn_slug": "fra.1", "odds_sport_key": "soccer_france_ligue_one"},
    "serie_a": {"label": "Serie A", "espn_slug": "ita.1", "odds_sport_key": "soccer_italy_serie_a"},
    "bundesliga": {"label": "Bundesliga", "espn_slug": "ger.1", "odds_sport_key": "soccer_germany_bundesliga"},
    "mls": {"label": "MLS", "espn_slug": "usa.1", "odds_sport_key": "soccer_usa_mls"},
    "liga_mx": {"label": "Liga MX", "espn_slug": "mex.1", "odds_sport_key": "soccer_mexico_ligamx"},
    "championship": {"label": "English Championship", "espn_slug": "eng.2", "odds_sport_key": "soccer_efl_champ"},
    "leagues_cup": {"label": "Leagues Cup", "espn_slug": "concacaf.leagues.cup", "odds_sport_key": None},
    "champions_league": {"label": "Champions League", "espn_slug": "uefa.champions", "odds_sport_key": "soccer_uefa_champs_league"},
    "brazil_serie_a": {"label": "Brazil Serie A", "espn_slug": "bra.1", "odds_sport_key": "soccer_brazil_campeonato"},
    "argentina_primera": {"label": "Argentina Primera Division", "espn_slug": "arg.1", "odds_sport_key": "soccer_argentina_primera_division"},
    "portugal_primeira": {"label": "Portugal Primeira Liga", "espn_slug": "por.1", "odds_sport_key": "soccer_portugal_primeira_liga"},
    "turkey_super_lig": {"label": "Turkey Super Lig", "espn_slug": "tur.1", "odds_sport_key": "soccer_turkey_super_league"},
    # -- added 2026-09-15 --
    "efl_cup": {"label": "EFL Cup", "espn_slug": "eng.league_cup", "odds_sport_key": None},
    "eredivisie": {"label": "Eredivisie", "espn_slug": "ned.1", "odds_sport_key": None},
    "switzerland_super_league": {"label": "Super League (Switzerland)", "espn_slug": "sui.1", "odds_sport_key": None},
    "scotland_premiership": {"label": "Premiership (Scotland)", "espn_slug": "sco.1", "odds_sport_key": None},
    "coppa_italia": {"label": "Coppa Italia", "espn_slug": "ita.coppa_italia", "odds_sport_key": None},
    "copa_libertadores": {"label": "Copa Libertadores", "espn_slug": "conmebol.libertadores", "odds_sport_key": None},
    "copa_sudamericana": {"label": "Copa Sudamericana", "espn_slug": "conmebol.sudamericana", "odds_sport_key": None},
    "israel_premier_league": {"label": "Premier League (Israel)", "espn_slug": "isr.1", "odds_sport_key": None},
    "europa_league": {"label": "UEFA Europa League", "espn_slug": "uefa.europa", "odds_sport_key": None},
    "england_league_one": {"label": "England League 1", "espn_slug": "eng.3", "odds_sport_key": None},
    "england_league_two": {"label": "England League 2", "espn_slug": "eng.4", "odds_sport_key": None},
}


def espn_slug(league: str) -> str:
    return LEAGUES[league]["espn_slug"]


def odds_sport_key(league: str) -> str | None:
    return LEAGUES[league]["odds_sport_key"]


def label(league: str) -> str:
    return LEAGUES[league]["label"]
