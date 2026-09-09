"""The 14 leagues in this build's Soccer HUB -- one static registry, not 14 separate sport
packages (14 near-identical packages would be enormous duplication; a single sports/soccer/
package parameterized by `league` throughout is the right fit -- confirmed by reading the
existing sports/<sport>/ pattern before proposing this).

Every ESPN slug below was verified live 2026-09-04 against
site.api.espn.com/apis/site/v2/sports/soccer/{espn_slug}/scoreboard (all returned real,
correctly-named league data). `espn_slug` "Leagues Cup" (concacaf.leagues.cup) is a
nonstandard slug found by trial, not a documented one -- most likely to drift if ESPN
reorganizes their soccer paths.

`odds_sport_key` is None for Leagues Cup: verified live that The Odds API's full sports list
has direct keys for the other 13 leagues but no Leagues Cup entry at all. Leagues Cup still
gets full ESPN-sourced coverage (schedule/roster/stats/injury gate) -- it just never gets
--odds data. Callers must handle a None odds_sport_key explicitly (skip odds pulls, don't
crash) rather than assume every league has one.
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
}


def espn_slug(league: str) -> str:
    return LEAGUES[league]["espn_slug"]


def odds_sport_key(league: str) -> str | None:
    return LEAGUES[league]["odds_sport_key"]


def label(league: str) -> str:
    return LEAGUES[league]["label"]
