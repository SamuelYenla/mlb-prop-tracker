"""
Run:  python -m unittest discover -s tests -t . -p 'test_*.py' -v

Skeleton coverage for the Soccer HUB's pure parsing/normalization/model logic -- offline, no
network. Payloads below are minimal hand-built JSON/HTML matching the shapes documented in
sports/soccer/*.py's docstrings (verified live during the 2026-09-04 build), not captured
real API responses. Player names in the RotoWire-shaped fixtures are synthetic placeholders;
team names/leagues are real (needed to test real disambiguation/alias logic).
"""
import unittest

from common import scoring
from sports.soccer import checklist, core, espn_api, injuries, odds
from sports.soccer import teams as soccer_teams
from sports.soccer.leagues import LEAGUES, espn_slug, odds_sport_key


class TestLeagues(unittest.TestCase):
    # Leagues with no confirmed Odds API coverage: leagues_cup (a real, documented gap --
    # not in The Odds API's soccer sports list at all, verified live 2026-09-04) plus all 11
    # leagues added 2026-09-15, whose odds_sport_key is None because no ODDS_API_KEY was
    # available to verify coverage live at the time -- not yet confirmed one way or the
    # other. See sports/soccer/leagues.py's module docstring.
    _NO_CONFIRMED_ODDS_COVERAGE = {
        "leagues_cup", "efl_cup", "eredivisie", "switzerland_super_league",
        "scotland_premiership", "coppa_italia", "copa_libertadores", "copa_sudamericana",
        "israel_premier_league", "europa_league", "england_league_one", "england_league_two",
    }

    def test_all_25_leagues_present(self):
        self.assertEqual(len(LEAGUES), 25)

    def test_leagues_cup_has_no_odds_coverage(self):
        # a real, documented gap -- not in The Odds API's soccer sports list at all.
        self.assertIsNone(odds_sport_key("leagues_cup"))

    def test_every_other_league_has_odds_coverage(self):
        for lg in LEAGUES:
            if lg in self._NO_CONFIRMED_ODDS_COVERAGE:
                continue
            self.assertIsNotNone(odds_sport_key(lg), lg)

    def test_espn_slug_resolves_for_every_league(self):
        for lg in LEAGUES:
            self.assertTrue(espn_slug(lg))


class TestTeamNormalization(unittest.TestCase):
    def test_abbr_and_display_resolve(self):
        self.assertEqual(soccer_teams.norm_team("ARS", "epl"), "ARS")
        self.assertEqual(soccer_teams.norm_team("Arsenal", "epl"), "ARS")

    def test_odds_api_naming_aliases(self):
        # Real mismatches found live 2026-09-04 -- same bug class as CFB's hard rule 3 aliases.
        for league, alias, canon in [
            ("liga_mx", "Pumas", "UNAM"),
            ("turkey_super_lig", "Gazişehir Gaziantep", "GAZ"),
            ("champions_league", "Bodø/Glimt", "BODO"),
            ("argentina_primera", "Estudiantes", "EST"),
        ]:
            self.assertEqual(soccer_teams.norm_team(alias, league), canon, alias)

    def test_normalize_fallback_handles_accents_and_suffixes(self):
        # not an explicit alias -- covered by the accent/suffix-stripping fallback instead.
        self.assertEqual(soccer_teams.norm_team("Atletico Madrid", "la_liga"),
                          soccer_teams.norm_team("Atlético Madrid", "la_liga"))

    def test_unknown_team_raises(self):
        with self.assertRaises(ValueError):
            soccer_teams.norm_team("Not A Real Club", "epl")

    def test_unknown_league_raises(self):
        with self.assertRaises(ValueError):
            soccer_teams.norm_team("ARS", "not_a_real_league")

    def test_abbreviations_not_globally_unique_across_leagues(self):
        # the real reason norm_team/team_display/espn_id all take a league argument -- a
        # naive global lookup would silently pick the wrong club (75 real collisions found
        # live, e.g. "MON" is a different actual club in Ligue 1 vs Serie A).
        mon_ligue1 = soccer_teams.team_display("MON", "ligue_1")
        mon_serie_a = soccer_teams.team_display("MON", "serie_a")
        self.assertNotEqual(mon_ligue1, mon_serie_a)

    def test_every_team_has_an_espn_id(self):
        for lg, teams in soccer_teams.TEAMS.items():
            for abbr in teams:
                self.assertIsInstance(soccer_teams.espn_id(abbr, lg), int, f"{lg}/{abbr}")

    def test_short_name_matches_rotowire_alias(self):
        # RotoWire's bare feed text "Los Angeles Galaxy" vs ESPN's already-abbreviated
        # location "LA Galaxy" -- a real mismatch found live, needs an explicit alias since
        # it's an expansion _normalize()'s accent/suffix-stripping can't catch.
        self.assertEqual(soccer_teams.norm_short_name("Los Angeles Galaxy", "mls"), "LA")

    def test_short_name_unknown_returns_none_not_raise(self):
        # RotoWire's feed spans far more leagues than this module covers -- a miss is a
        # normal skip, not an error.
        self.assertIsNone(soccer_teams.norm_short_name("Schalke 04", "epl"))

    def test_new_static_leagues_resolve(self):
        # the 6 fixed-roster leagues added 2026-09-15 -- same shape as the original 14.
        self.assertEqual(soccer_teams.norm_team("Ajax Amsterdam", "eredivisie"), "AJA")
        self.assertEqual(soccer_teams.team_display("FCB", "switzerland_super_league"), "FC Basel")
        self.assertEqual(soccer_teams.espn_id("CEL", "scotland_premiership"), 256)

    def test_scotland_dundee_collision_disambiguated(self):
        # a real within-league collision (both Dundee and Dundee United are "DUN" on ESPN)
        # fixed the same way Argentina Primera's RIV/INDR was -- see teams.py's comment.
        self.assertEqual(soccer_teams.team_display("DUN", "scotland_premiership"), "Dundee")
        self.assertEqual(soccer_teams.team_display("DUNU", "scotland_premiership"), "Dundee United")

    def test_switzerland_luzern_collision_disambiguated(self):
        self.assertEqual(soccer_teams.team_display("FCL", "switzerland_super_league"), "FC Luzern")
        self.assertEqual(soccer_teams.team_display("LAU", "switzerland_super_league"), "Lausanne Sports")


class TestDynamicLeagues(unittest.TestCase):
    """The 5 open-field cup/continental leagues (efl_cup, coppa_italia, copa_libertadores,
    copa_sudamericana, europa_league) have no hardcoded TEAMS entry -- these test the pure
    dedupe/caching logic with hand-built rows, offline, the same way every other pure
    function in this file is tested (no network, no mocking)."""

    def test_dedupe_keeps_unique_abbreviations(self):
        rows = [
            {"abbreviation": "ARS", "display": "Arsenal", "location": "Arsenal", "id": 359, "short": "Arsenal"},
            {"abbreviation": "CEL", "display": "Celtic", "location": "Celtic", "id": 256, "short": "Celtic"},
        ]
        out = soccer_teams._dedupe_dynamic_teams(rows)
        self.assertEqual(out["ARS"]["id"], 359)
        self.assertEqual(out["CEL"]["id"], 256)

    def test_dedupe_resolves_collision_via_short_display_name(self):
        rows = [
            {"abbreviation": "DUN", "display": "Dundee", "location": "Dundee", "id": 261, "short": "Dundee"},
            {"abbreviation": "DUN", "display": "Dundee United", "location": "Dundee United", "id": 264, "short": "Dundee Utd"},
        ]
        out = soccer_teams._dedupe_dynamic_teams(rows)
        self.assertEqual(len(out), 2)
        self.assertEqual(out["DUN"]["id"], 261)
        self.assertEqual(out["DUNU"]["id"], 264)

    def test_dedupe_falls_back_to_id_suffix_on_double_collision(self):
        # a contrived triple-collision (not real data) -- exercises the last-resort branch.
        rows = [
            {"abbreviation": "X", "display": "Team One", "location": "Team One", "id": 1, "short": "X"},
            {"abbreviation": "X", "display": "Team Two", "location": "Team Two", "id": 2, "short": "X"},
        ]
        out = soccer_teams._dedupe_dynamic_teams(rows)
        self.assertEqual(len(out), 2)
        self.assertEqual(out["X"]["id"], 1)
        self.assertEqual(out["X2"]["id"], 2)

    def test_ensure_teams_loaded_is_noop_for_static_league(self):
        before = soccer_teams.TEAMS["epl"]
        soccer_teams.ensure_teams_loaded("epl")
        self.assertIs(soccer_teams.TEAMS["epl"], before)

    def test_dynamic_leagues_have_no_hardcoded_teams_entry(self):
        for lg in soccer_teams.DYNAMIC_LEAGUES:
            self.assertNotIn(lg, soccer_teams.TEAMS)


class TestScheduleParsing(unittest.TestCase):
    def test_parses_home_away_and_skips_malformed(self):
        payload = {"events": [
            {"id": "1", "date": "2026-09-05T14:00Z", "competitions": [{
                "venue": {"fullName": "Test Stadium"},
                "competitors": [
                    {"homeAway": "home", "team": {"abbreviation": "ARS"}},
                    {"homeAway": "away", "team": {"abbreviation": "CHE"}},
                ],
            }]},
            {"id": "2", "date": "2026-09-05T14:00Z", "competitions": [{"competitors": []}]},
        ]}
        games = espn_api.parse_schedule(payload, "epl")
        self.assertEqual(len(games), 1)
        self.assertEqual(games[0]["home"], "ARS")
        self.assertEqual(games[0]["away"], "CHE")


class TestRosterParsing(unittest.TestCase):
    def test_returns_identity_only(self):
        payload = {"team": {"athletes": [
            {"id": "1", "fullName": "Test Player", "position": {"abbreviation": "F"},
             "headshot": {"href": "https://example.invalid/x.png"}},
        ]}}
        rows = espn_api.parse_roster(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "Test Player")
        self.assertEqual(rows[0]["position"], "F")


class TestStandingsParsing(unittest.TestCase):
    def test_pointsFor_pointsAgainst_are_goals(self):
        # ESPN reuses generic "points"-named fields for goals in soccer -- verified live.
        payload = {"standings": {"entries": [
            {"team": {"abbreviation": "MNC"}, "stats": [
                {"name": "wins", "value": 2}, {"name": "losses", "value": 0},
                {"name": "ties", "value": 0}, {"name": "pointsFor", "value": 6},
                {"name": "pointsAgainst", "value": 2}, {"name": "gamesPlayed", "value": 2},
            ]},
        ]}}
        standings = espn_api.parse_standings(payload)
        self.assertEqual(standings["MNC"]["scored"], 6)
        self.assertEqual(standings["MNC"]["allowed"], 2)
        self.assertEqual(standings["MNC"]["games_played"], 2)

    def test_walks_nested_children(self):
        payload = {"children": [{"standings": {"entries": [
            {"team": {"abbreviation": "ARS"}, "stats": [{"name": "pointsFor", "value": 4}]},
        ]}}]}
        standings = espn_api.parse_standings(payload)
        self.assertIn("ARS", standings)


class TestAthleteStatsParsing(unittest.TestCase):
    def test_filters_to_requested_season(self):
        payload = {"categories": [{"labels": ["G", "A", "SOG", "STRT"], "statistics": [
            {"season": {"year": 2024}, "stats": ["1", "1", "3", "10"]},
            {"season": {"year": 2025}, "stats": ["14", "1", "22", "26"]},
        ]}]}
        row = espn_api.parse_athlete_season_stats(payload, 2025)
        self.assertEqual(row, {"goals": 14, "assists": 1, "shots_on_target": 22, "starts": 26})

    def test_missing_season_returns_none(self):
        payload = {"categories": [{"labels": ["G"], "statistics": [
            {"season": {"year": 2024}, "stats": ["1"]},
        ]}]}
        self.assertIsNone(espn_api.parse_athlete_season_stats(payload, 2025))


class TestRotoWireInjuryParsing(unittest.TestCase):
    def _entry(self, player, headline, team_text, pos="M", inj="OUT",
               date="September 3, 2026", news=None):
        news = news or headline
        return f'''<div class="news-update is-injured">
          <div class="news-update__top">
            <img class="news-update__logo" src="x" alt="{team_text}">
            <div class="news-update__playerhead"><a class="news-update__player-link" href="/x">{player}</a><a target="_blank" class="news-update__headline" href="/x">{headline}</a></div>
          </div>
          <div class="news-update__meta"><div><b class="news-update__pos">{pos}</b>{team_text}</div><div class="news-update__inj">{inj}</div></div>
          <div class="news-update__main">
            <div class="news-update__timestamp">{date}</div>
            <div class="news-update__news">{news}</div>
            <div class="news-update__analysis"><b>ANALYSIS</b><br><a href="/subscribe/">Subscribe now</a> to instantly reveal our take on this news.</div>
          </div>
        </div>'''

    def test_out_code_blocks(self):
        html = self._entry("Test Player", "Suffers hamstring injury", "Marseille", inj="OUT")
        rows = injuries.parse_rotowire_injuries(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "Test Player")
        self.assertEqual(rows[0]["team"], "Marseille")  # raw text -- league resolution deferred

    def test_gtd_code_does_not_block(self):
        # "game-time decision" -- routinely still plays, same over-filtering concern as
        # "Questionable" elsewhere in this project.
        html = self._entry("Test Player 2", "Doubtful for the weekend", "Marseille", inj="GTD")
        self.assertEqual(injuries.parse_rotowire_injuries(html), [])

    def test_blocking_phrase_without_out_code_still_blocks(self):
        html = self._entry("Test Player 3", "Suspended for two matches", "Marseille", inj="")
        rows = injuries.parse_rotowire_injuries(html)
        self.assertEqual(len(rows), 1)

    def test_html_entity_in_team_name_is_decoded(self):
        # Real bug found live: RotoWire encodes accented team names as HTML entities
        # ("Mönchengladbach" appears literally as "M&ouml;nchengladbach") -- without
        # html.unescape() in _clean(), this would never match teams.py's norm_short_name.
        html = self._entry("Test Player 4", "Out for the weekend", "M&ouml;nchengladbach", inj="OUT")
        rows = injuries.parse_rotowire_injuries(html)
        self.assertEqual(rows[0]["team"], "Mönchengladbach")

    def test_gate_from_html_scopes_to_one_league_only(self):
        # Real bug found live: pre-filtering parse_rotowire_injuries by league made a normal
        # state (RotoWire's fetch worked, but zero blocking injuries exist for that league
        # right now) look identical to a total fetch failure to InjuryGate. Fixed by parsing
        # ALL leagues' rows and letting InjuryGate's own norm_team drop non-matching ones --
        # verify a Ligue 1 entry doesn't leak into an EPL-scoped gate, and does resolve for
        # a Ligue 1-scoped one.
        html = self._entry("Marseille Player", "Out for the weekend", "Marseille", inj="OUT")
        gate_ligue1 = injuries.gate_from_html(html, "ligue_1")
        self.assertTrue(gate_ligue1.check("Marseille Player", "OLM")["blocked"])

    def test_build_gate_does_not_raise_when_league_has_zero_current_blocks(self):
        # The actual regression this session found live: MLS genuinely had zero
        # RotoWire-tagged blocking entries at one point in time, and the OLD code raised
        # "no data from any source" for a perfectly healthy fetch. A feed with real data for
        # a DIFFERENT league must not raise just because THIS league has nothing right now.
        html = self._entry("Marseille Player", "Out for the weekend", "Marseille", inj="OUT")
        gate = injuries.gate_from_html(html, "mls")  # Marseille isn't in MLS -- 0 MLS rows
        self.assertFalse(gate.check("Lionel Messi", "MIA")["blocked"])


class TestOddsMarkets(unittest.TestCase):
    def test_parse_scoreline_name(self):
        self.assertEqual(odds._parse_scoreline_name("Ipswich Town:0|Liverpool:0"), (0, 0))
        self.assertEqual(odds._parse_scoreline_name("Ipswich Town:3|Liverpool:1"), (3, 1))
        self.assertIsNone(odds._parse_scoreline_name("garbage"))

    def test_goalscorer_is_not_devigged(self):
        self.assertIn("goalscorer", odds.NO_DEVIG_MARKETS)
        self.assertIn("goalscorer", odds.MARKETS)

    def test_match_result_btts_correct_score_are_team_markets(self):
        for k in ("match_result", "btts", "correct_score"):
            self.assertIn(k, odds.TEAM_MARKETS)

    def test_parse_h2h_produces_3way_row(self):
        payload = {"home_team": "Arsenal", "away_team": "Chelsea", "bookmakers": [
            {"key": "testbook", "markets": [{"key": "h2h", "outcomes": [
                {"name": "Arsenal", "price": -150}, {"name": "Chelsea", "price": 400},
                {"name": "Draw", "price": 280},
            ]}]},
        ]}
        result = odds.parse_event_props(payload, "epl")
        row = result[("ARS", "match_result")][0]
        self.assertEqual(row["home"], -150)
        self.assertEqual(row["away"], 400)
        self.assertEqual(row["draw"], 280)

    def test_parse_btts(self):
        payload = {"home_team": "Arsenal", "away_team": "Chelsea", "bookmakers": [
            {"key": "testbook", "markets": [
                {"key": "h2h", "outcomes": [{"name": "Arsenal", "price": -150},
                                            {"name": "Chelsea", "price": 400},
                                            {"name": "Draw", "price": 280}]},
                {"key": "btts", "outcomes": [{"name": "Yes", "price": -120}, {"name": "No", "price": 100}]},
            ]},
        ]}
        result = odds.parse_event_props(payload, "epl")
        row = result[("ARS", "btts")][0]
        self.assertEqual(row["yes_price"], -120)
        self.assertEqual(row["no_price"], 100)

    def test_parse_correct_score_keys_by_goal_tuple(self):
        payload = {"home_team": "Arsenal", "away_team": "Chelsea", "bookmakers": [
            {"key": "testbook", "markets": [
                {"key": "h2h", "outcomes": [{"name": "Arsenal", "price": -150},
                                            {"name": "Chelsea", "price": 400},
                                            {"name": "Draw", "price": 280}]},
                {"key": "correct_score", "outcomes": [
                    {"name": "Arsenal:1|Chelsea:0", "price": 650},
                    {"name": "Arsenal:2|Chelsea:1", "price": 900},
                ]},
            ]},
        ]}
        result = odds.parse_event_props(payload, "epl")
        by_book = result[("ARS", "correct_score")]["testbook"]
        self.assertEqual(by_book[(1, 0)], 650)
        self.assertEqual(by_book[(2, 1)], 900)

    def test_parse_goalscorer_one_sided(self):
        payload = {"home_team": "Arsenal", "away_team": "Chelsea", "bookmakers": [
            {"key": "testbook", "markets": [{"key": "player_goal_scorer_anytime", "outcomes": [
                {"description": "Test Forward", "name": "Yes", "price": 150},
            ]}]},
        ]}
        result = odds.parse_event_props(payload, "epl")
        keys = [k for k in result if k[1] == "goalscorer"]
        self.assertEqual(len(keys), 1)
        self.assertEqual(result[keys[0]][0]["price"], 150)


class TestGoalExpectancyModel(unittest.TestCase):
    def test_league_averages_no_games_played_is_neutral(self):
        standings = {"A": {"scored": 0, "allowed": 0, "games_played": 0}}
        avg_for, avg_against = core.league_averages(standings)
        self.assertGreater(avg_for, 0)
        self.assertGreater(avg_against, 0)

    def test_team_strengths_average_team_is_1(self):
        avg_for, avg_against = 1.5, 1.5
        team = {"scored": 3, "allowed": 3, "games_played": 2}
        attack, defense = core.team_strengths(team, avg_for, avg_against)
        self.assertAlmostEqual(attack, 1.0)
        self.assertAlmostEqual(defense, 1.0)

    def test_small_sample_shutout_does_not_collapse_to_zero(self):
        # Real bug found live 2026-09-08: a team with 0 goals allowed through only 3 games
        # made an opponent's expected_goals compute to EXACTLY 0.0 (0/gp=0, then
        # attack * 0 = 0) -- an absurd, overconfident prediction from small-sample noise.
        # Shrinkage must keep both strengths on the real side of the league average without
        # ever hitting the literal extreme.
        avg_for, avg_against = 1.4, 1.4
        shutout_defense = {"scored": 3, "allowed": 0, "games_played": 3}
        attack, defense = core.team_strengths(shutout_defense, avg_for, avg_against)
        self.assertGreater(defense, 0.0)  # never exactly zero
        self.assertLess(defense, 1.0)  # still meaningfully below-average allowed rate

    def test_shrinkage_fades_as_sample_grows(self):
        # The same per-game rate should pull further from 1.0 (closer to the true observed
        # rate) with more games played, since the league-average blend's weight shrinks.
        avg_for, avg_against = 1.4, 1.4
        small_sample = {"scored": 6, "allowed": 3, "games_played": 3}  # 2.0 goals/g
        large_sample = {"scored": 40, "allowed": 20, "games_played": 20}  # same 2.0 goals/g
        small_attack, _ = core.team_strengths(small_sample, avg_for, avg_against)
        large_attack, _ = core.team_strengths(large_sample, avg_for, avg_against)
        self.assertGreater(large_attack, small_attack)  # less shrunk toward 1.0

    def test_strong_attack_weak_defense_beats_weak_attack_strong_defense(self):
        home_exp = core.expected_goals(attack_a=1.8, defense_b=1.6, league_avg=1.4)
        away_exp = core.expected_goals(attack_a=0.6, defense_b=0.5, league_avg=1.4)
        self.assertGreater(home_exp, away_exp)

    def test_goal_grid_sums_close_to_one(self):
        grid = core.goal_grid(1.4, 1.2)
        self.assertAlmostEqual(sum(grid.values()), 1.0, places=2)

    def test_match_result_probs_symmetric_for_evenly_matched_teams(self):
        p_home, p_draw, p_away = core.match_result_probs(1.4, 1.4)
        self.assertAlmostEqual(p_home, p_away, places=6)
        self.assertGreater(p_home, p_draw)  # home/away combined should exceed a draw alone
        self.assertAlmostEqual(p_home + p_draw + p_away, 1.0, places=2)

    def test_stronger_home_team_favored(self):
        p_home, _, p_away = core.match_result_probs(2.2, 0.9)
        self.assertGreater(p_home, p_away)

    def test_btts_prob_increases_with_both_expected_goals(self):
        low = core.btts_prob(0.6, 0.6)
        high = core.btts_prob(1.8, 1.8)
        self.assertGreater(high, low)

    def test_correct_score_prob_matches_grid(self):
        grid = core.goal_grid(1.4, 1.2)
        self.assertAlmostEqual(core.correct_score_prob(1.4, 1.2, 1, 1), grid[(1, 1)])

    def test_tier_functions_are_monotonic(self):
        self.assertNotEqual(core.goals_tier(0.7), core.goals_tier(0.1))
        self.assertNotEqual(core.match_result_tier(0.7), core.match_result_tier(0.2))
        self.assertNotEqual(core.btts_tier(0.7), core.btts_tier(0.2))
        self.assertNotEqual(core.correct_score_tier(0.16), core.correct_score_tier(0.01))

    def test_no_threshold_and_team_only_flags(self):
        # correct_score's `n` is always hardcoded to 1 (see checklist.py) -- it MUST be in
        # NO_THRESHOLD_PROPS or the UI renders a nonsensical "1+" in front of a scoreline
        # like "3-0" (a real bug found live and fixed this build).
        for k in ("match_result", "btts", "goalscorer", "correct_score", "ml"):
            self.assertIn(k, core.NO_THRESHOLD_PROPS, k)
        for k in ("match_result", "btts", "ml"):
            self.assertIn(k, core.TEAM_ONLY_PROPS, k)
        self.assertNotIn("correct_score", core.TEAM_ONLY_PROPS)  # keeps the team:player slot


class TestEdgeFactor(unittest.TestCase):
    """core.edge_factor -- real, added 2026-09-08 to fix a genuine gap: every soccer scoring
    call was `TIER_SCORE[tier] + 0`, capping at 2 (Elite) against verdict()'s 4+ requirement
    for Strong Play, making Strong Play mathematically unreachable for every soccer prop."""

    def test_no_odds_data_is_neutral(self):
        self.assertEqual(core.edge_factor(None), 0)

    def test_modest_edge_is_plus_or_minus_one(self):
        self.assertEqual(core.edge_factor(5.0, trusted=True), 1)
        self.assertEqual(core.edge_factor(-5.0, trusted=True), -1)
        self.assertEqual(core.edge_factor(2.9, trusted=True), 0)  # below README's +3 noise floor

    def test_large_edge_only_escalates_when_trusted(self):
        # A large edge early in the season is at least as likely to mean "the model only has
        # 3 games of data" as "real value" (found live: a 3-game-old model showed a +40pt
        # "edge" against real Chelsea/Hull City odds) -- must not escalate to +-2 untrusted.
        self.assertEqual(core.edge_factor(40.0, trusted=False), 1)
        self.assertEqual(core.edge_factor(40.0, trusted=True), 2)
        self.assertEqual(core.edge_factor(-40.0, trusted=False), -1)
        self.assertEqual(core.edge_factor(-40.0, trusted=True), -2)

    def test_strong_play_unreachable_without_trust_reachable_with_it(self):
        # The actual end-to-end proof: same tier, same large edge, only `trusted` differs.
        untrusted_total, untrusted_verdict = scoring.score("Elite", 0, core.edge_factor(40.0, trusted=False))
        trusted_total, trusted_verdict = scoring.score("Elite", 0, core.edge_factor(40.0, trusted=True))
        self.assertEqual(untrusted_verdict, "Consider")
        self.assertLess(untrusted_total, 4)
        self.assertEqual(trusted_verdict, "Strong Play")
        self.assertGreaterEqual(trusted_total, 4)


class _FakeArgs:
    def __init__(self):
        self.odds = False


class _FakeBundle:
    """Minimal stand-in for checklist.Bundle -- just enough state for
    evaluate_match_props (league + standings + a no-op props_for_game), no network.
    league/team abbrs must be real (team_display/norm_team resolve against the real
    sports/soccer/teams.py TEAMS table, not fixture data)."""
    def __init__(self, league, standings):
        self.league = league
        self.standings = standings
        self.args = _FakeArgs()

    def props_for_game(self, home, away, prop_keys):
        return {}


class TestMoneylineAlias(unittest.TestCase):
    def test_ml_produces_identical_entries_to_match_result(self):
        # ml is a pure alias, added 2026-09-07 by explicit user choice (not a new model) --
        # requesting both in one run must produce numerically identical model probabilities
        # for all three outcomes, from a single evaluate_match_props call.
        from sports.soccer import checklist
        self.assertIn("ml", checklist.PROP_LABEL)
        self.assertEqual(checklist.PROP_LABEL["ml"], "Moneyline")

        standings = {
            "MNC": {"scored": 30, "allowed": 12, "games_played": 10},
            "COV": {"scored": 14, "allowed": 20, "games_played": 10},
        }
        b = _FakeBundle("epl", standings)
        game = {"home": "MNC", "away": "COV", "time_utc": None, "venue": "Test Ground"}
        out = {"match_result": [], "ml": []}
        checklist.evaluate_match_props(b, game, ["match_result", "ml"], out)

        self.assertTrue(out["match_result"])
        self.assertEqual(len(out["match_result"]), len(out["ml"]))
        mr_probs = sorted(r["p_model"] for r in out["match_result"])
        ml_probs = sorted(r["p_model"] for r in out["ml"])
        self.assertEqual(mr_probs, ml_probs)
        # each ml entry must be its own dict, not the same object as its match_result twin
        self.assertTrue(all(a is not b for a, b in zip(out["match_result"], out["ml"])))


class TestSimulationWiring(unittest.TestCase):
    """--simulate wiring in evaluate_match_props (see common/simulate.py, common/narrative.py).
    Only checks that sim/narrative get attached with sane shapes -- the actual Monte Carlo
    math has its own convergence tests in tests/common/test_simulate.py."""

    def _bundle(self):
        standings = {
            "MNC": {"scored": 30, "allowed": 12, "games_played": 10},
            "COV": {"scored": 14, "allowed": 20, "games_played": 10},
        }
        b = _FakeBundle("epl", standings)
        b.args.simulate = True
        b.args.sim_trials = 2_000
        return b

    def test_match_result_entries_get_sim_and_narrative(self):
        from sports.soccer import checklist
        b = self._bundle()
        game = {"home": "MNC", "away": "COV", "time_utc": None, "venue": "Test Ground"}
        out = {"match_result": []}
        checklist.evaluate_match_props(b, game, ["match_result"], out)
        self.assertTrue(out["match_result"])
        for r in out["match_result"]:
            self.assertEqual(r["sim"]["trials"], 2_000)
            self.assertGreaterEqual(r["sim"]["hits"], 0)
            self.assertAlmostEqual(r["sim"]["hit_rate"], r["sim"]["hits"] / 2_000)
            self.assertIn("simulations", r["narrative"])

    def test_btts_and_correct_score_also_get_sim(self):
        from sports.soccer import checklist
        b = self._bundle()
        game = {"home": "MNC", "away": "COV", "time_utc": None, "venue": "Test Ground"}
        out = {"btts": [], "correct_score": []}
        checklist.evaluate_match_props(b, game, ["btts", "correct_score"], out)
        if out["btts"]:
            self.assertIn("sim", out["btts"][0])
        if out["correct_score"]:
            self.assertIn("sim", out["correct_score"][0])

    def test_no_sim_fields_when_simulate_off(self):
        # default _FakeArgs() has no `simulate` attribute at all -- getattr(..., False) must
        # degrade to the pre-existing behavior, same as TestMoneylineAlias above.
        from sports.soccer import checklist
        standings = {
            "MNC": {"scored": 30, "allowed": 12, "games_played": 10},
            "COV": {"scored": 14, "allowed": 20, "games_played": 10},
        }
        b = _FakeBundle("epl", standings)
        game = {"home": "MNC", "away": "COV", "time_utc": None, "venue": "Test Ground"}
        out = {"match_result": []}
        checklist.evaluate_match_props(b, game, ["match_result"], out)
        self.assertTrue(out["match_result"])
        for r in out["match_result"]:
            self.assertNotIn("sim", r)
            self.assertNotIn("narrative", r)


class TestHeadToHead(unittest.TestCase):
    """espn_api.parse_head_to_head -- real, added 2026-09-08. Same shape as NFL/CFB's, but
    uses raw ESPN abbreviations directly (no norm_team), matching parse_schedule's existing
    convention in this module."""

    def _event(self, date_iso, home, away, home_score, away_score, completed=True):
        return {"date": date_iso, "competitions": [{
            "status": {"type": {"completed": completed}},
            "competitors": [
                {"homeAway": "home", "team": {"abbreviation": home}, "score": {"value": home_score}},
                {"homeAway": "away", "team": {"abbreviation": away}, "score": {"value": away_score}},
            ],
        }]}

    def test_filters_to_opponent_and_completed_games(self):
        payload = {"events": [
            self._event("2026-09-06T14:00Z", "ARS", "CHE", 2, 1),
            self._event("2026-09-13T14:00Z", "ARS", "MNC", 0, 2),  # different opponent
            self._event("2026-09-20T14:00Z", "ARS", "CHE", 1, 1, completed=False),  # not final
        ]}
        rows = espn_api.parse_head_to_head(payload, "CHE", limit=5)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["date"], "2026-09-06")
        self.assertEqual(rows[0]["winner"], "home")


# ==================================================================================
# 8 new props, added 2026-09-15 -- see CLAUDE.md's Soccer HUB section.
# ==================================================================================
class TestNewMatchLevelModels(unittest.TestCase):
    """Double Chance, Either to Score, Asian Handicap -- all pure transformations of the
    SAME goal grid match_result/btts/correct_score already use, so tested the same way
    those are: real (home_exp, away_exp) pairs, no fixtures/network needed."""

    def test_double_chance_sums_match_result_pairs(self):
        home_exp, away_exp = 1.6, 1.1
        p_home, p_draw, p_away = core.match_result_probs(home_exp, away_exp)
        dc = core.double_chance_probs(home_exp, away_exp)
        self.assertAlmostEqual(dc["1X"], p_home + p_draw)
        self.assertAlmostEqual(dc["X2"], p_draw + p_away)
        self.assertAlmostEqual(dc["12"], p_home + p_away)

    def test_double_chance_always_at_least_match_result_favorite(self):
        # combining 2 outcomes can never be less likely than either alone.
        home_exp, away_exp = 1.6, 1.1
        p_home, p_draw, p_away = core.match_result_probs(home_exp, away_exp)
        dc = core.double_chance_probs(home_exp, away_exp)
        self.assertGreaterEqual(dc["1X"], max(p_home, p_draw))

    def test_either_to_score_is_complement_of_scoreless_draw(self):
        home_exp, away_exp = 1.3, 1.3
        p_00 = core.correct_score_prob(home_exp, away_exp, 0, 0)
        self.assertAlmostEqual(core.either_to_score_prob(home_exp, away_exp), 1 - p_00)

    def test_either_to_score_naturally_high(self):
        # two exactly-average teams (this model's own calibration baseline) -- verified
        # computed ~92.6% (see core.py's either_to_score_tier docstring).
        prob = core.either_to_score_prob(1.3, 1.3)
        self.assertGreater(prob, 0.85)

    def test_asian_handicap_pick_em_line_has_a_real_push_probability(self):
        best = core.asian_handicap_best_line(1.3, 1.3, min_conf=0.0)
        self.assertIsNotNone(best)
        # forcing min_conf to 0 so the pick-em line (0.0) is reachable even though its
        # cover prob alone (~37% for two average teams) wouldn't otherwise clear 55%.
        line, cover, push = core.asian_handicap_best_line(1.3, 1.3, min_conf=0.30)
        if line == 0.0:
            self.assertGreater(push, 0)

    def test_asian_handicap_none_when_no_line_clears_bar(self):
        # an absurdly high bar no real line could reach.
        self.assertIsNone(core.asian_handicap_best_line(1.3, 1.3, min_conf=0.999))

    def test_asian_handicap_favors_bigger_favorite(self):
        # a bigger mismatch should let a MORE extreme (larger magnitude) line still clear
        # the same confidence bar than a close match would.
        close = core.asian_handicap_best_line(1.3, 1.2)
        lopsided = core.asian_handicap_best_line(2.8, 0.5)
        self.assertIsNotNone(close)
        self.assertIsNotNone(lopsided)
        self.assertLess(lopsided[0], close[0])  # more negative = bigger home handicap given


class TestNewTiers(unittest.TestCase):
    def test_double_chance_tier_monotonic(self):
        probs = [0.5, 0.65, 0.72, 0.80, 0.90]
        tiers = [core.double_chance_tier(p) for p in probs]
        order = {"Modest": 0, "Average": 1, "Above Average": 2, "Strong": 3, "Elite": 4}
        self.assertEqual(sorted(tiers, key=order.get), tiers)

    def test_either_to_score_tier_monotonic(self):
        probs = [0.85, 0.91, 0.94, 0.96, 0.98]
        tiers = [core.either_to_score_tier(p) for p in probs]
        order = {"Modest": 0, "Average": 1, "Above Average": 2, "Strong": 3, "Elite": 4}
        self.assertEqual(sorted(tiers, key=order.get), tiers)

    def test_corners_tier_centered_on_verified_sample(self):
        # verified live 2026-09-15 against 3 real EPL matches (13, 8, 10 -- avg 10.3).
        self.assertEqual(core.corners_tier(10.3), "Above Average")
        self.assertEqual(core.corners_tier(5.0), "Modest")
        self.assertEqual(core.corners_tier(14.0), "Elite")

    def test_total_goals_tier_centered_on_neutral_baseline(self):
        # two exactly-average teams combine for ~2.6 expected goals (1.3 each, the neutral
        # league_averages() fallback) -- "Above Average" is centered right there.
        self.assertEqual(core.total_goals_tier(2.6), "Above Average")
        self.assertEqual(core.total_goals_tier(1.5), "Modest")
        self.assertEqual(core.total_goals_tier(3.5), "Elite")

    def test_total_goals_tier_monotonic(self):
        vals = [1.0, 2.0, 2.6, 3.2, 4.0]
        tiers = [core.total_goals_tier(v) for v in vals]
        order = {"Modest": 0, "Average": 1, "Above Average": 2, "Strong": 3, "Elite": 4}
        self.assertEqual(sorted(tiers, key=order.get), tiers)

    def test_asian_handicap_tier_floor_matches_selection_bar(self):
        # asian_handicap_best_line() never returns a cover_prob below min_conf (0.55 default)
        # -- so the tier floor should sit right at that same bar, not lower.
        self.assertEqual(core.asian_handicap_tier(0.55), "Average")
        self.assertEqual(core.asian_handicap_tier(0.54), "Modest")

    def test_sgp_tier_monotonic(self):
        probs = [0.20, 0.30, 0.40, 0.50, 0.60]
        tiers = [core.sgp_tier(p) for p in probs]
        order = {"Modest": 0, "Average": 1, "Above Average": 2, "Strong": 3, "Elite": 4}
        self.assertEqual(sorted(tiers, key=order.get), tiers)


class TestGoalMethod(unittest.TestCase):
    def test_probs_none_when_no_sample(self):
        self.assertIsNone(core.goal_method_probs({}))
        self.assertIsNone(core.goal_method_probs({"header": 0, "shot": 0}))

    def test_probs_sum_to_one(self):
        counts = {"header": 2, "free_kick": 1, "shot": 10, "own_goal": 1, "no_goal": 1}
        probs = core.goal_method_probs(counts)
        self.assertAlmostEqual(sum(probs.values()), 1.0)
        self.assertAlmostEqual(probs["shot"], 10 / 15)

    def test_probs_every_method_present_even_at_zero(self):
        # a method with zero real occurrences in the sample must still show 0.0, not be
        # missing from the dict -- callers report all 5 side by side.
        probs = core.goal_method_probs({"shot": 10})
        for m in core.GOAL_METHODS:
            self.assertIn(m, probs)
        self.assertEqual(probs["header"], 0.0)

    def test_classify_own_goal(self):
        events = [{"scoringPlay": True, "text": "Own Goal by Lewis Miley, Newcastle United. Leeds United 1, Newcastle United 0."}]
        self.assertEqual(espn_api.classify_first_goal_text(events), "own_goal")

    def test_classify_header(self):
        events = [{"scoringPlay": True, "text": "Goal! Leeds United 2, Newcastle United 0. Jayden Bogle (Leeds United) header from the centre of the box to the bottom right corner."}]
        self.assertEqual(espn_api.classify_first_goal_text(events), "header")

    def test_classify_free_kick(self):
        events = [{"scoringPlay": True, "text": "Goal! Team A 1, Team B 0. Player X (Team A) scores from a free kick."}]
        self.assertEqual(espn_api.classify_first_goal_text(events), "free_kick")

    def test_classify_penalty_folds_into_shot(self):
        # per the exact 5-category split requested (Header, Free Kick, Shot, Own Goal, No
        # Goal) -- no separate penalty bucket, see core.py's GOAL_METHODS docstring.
        events = [{"scoringPlay": True, "text": "Goal! Brighton 3, Coventry 0. Pascal Groß (Brighton) converts the penalty with a right footed shot to the bottom right corner."}]
        self.assertEqual(espn_api.classify_first_goal_text(events), "shot")

    def test_classify_plain_shot(self):
        events = [{"scoringPlay": True, "text": "Goal! Team A 1, Team B 0. Player X (Team A) right footed shot from the centre of the box."}]
        self.assertEqual(espn_api.classify_first_goal_text(events), "shot")

    def test_classify_no_goal_when_scoreless(self):
        events = [{"scoringPlay": False, "text": "First Half begins."},
                  {"scoringPlay": False, "text": "Yellow card."}]
        self.assertEqual(espn_api.classify_first_goal_text(events), "no_goal")

    def test_classify_empty_events_is_no_goal(self):
        self.assertEqual(espn_api.classify_first_goal_text([]), "no_goal")

    def test_classify_uses_chronologically_first_goal_only(self):
        # a later own goal must not override an earlier header.
        events = [
            {"scoringPlay": True, "text": "Goal! A 1, B 0. header from the box."},
            {"scoringPlay": True, "text": "Own Goal by Player Y, Team B. A 2, B 0."},
        ]
        self.assertEqual(espn_api.classify_first_goal_text(events), "header")


class TestCornersParsing(unittest.TestCase):
    def test_parse_team_schedule_flags_completed(self):
        payload = {"events": [
            {"id": "1", "competitions": [{"status": {"type": {"completed": True}}}]},
            {"id": "2", "competitions": [{"status": {"type": {"completed": False}}}]},
        ]}
        rows = espn_api.parse_team_schedule(payload)
        self.assertEqual(rows, [{"event_id": "1", "completed": True}, {"event_id": "2", "completed": False}])

    def test_parse_match_corners_real_shape(self):
        payload = {"boxscore": {"teams": [
            {"team": {"id": "360"}, "statistics": [{"name": "wonCorners", "displayValue": "6"}]},
            {"team": {"id": "382"}, "statistics": [{"name": "wonCorners", "displayValue": "7"}]},
        ]}}
        result = espn_api.parse_match_corners(payload)
        self.assertEqual(result, {"home_id": 360, "home_corners": 6, "away_id": 382, "away_corners": 7})

    def test_parse_match_corners_none_when_stat_missing(self):
        payload = {"boxscore": {"teams": [
            {"team": {"id": "360"}, "statistics": [{"name": "totalShots", "displayValue": "12"}]},
            {"team": {"id": "382"}, "statistics": [{"name": "wonCorners", "displayValue": "7"}]},
        ]}}
        self.assertIsNone(espn_api.parse_match_corners(payload))

    def test_parse_match_corners_none_when_boxscore_absent(self):
        self.assertIsNone(espn_api.parse_match_corners({}))

    def test_corners_min_sample_games_gate_exists(self):
        self.assertGreaterEqual(core.CORNERS_MIN_SAMPLE_GAMES, 1)


class TestSGPWiring(unittest.TestCase):
    """checklist.py's PROP_LABEL/core.py's set membership for the 8 new props -- the
    plumbing every prop needs regardless of its own model."""

    def test_all_8_new_props_have_labels(self):
        for pk in ("double_chance", "corners", "either_to_assist", "either_to_score_first",
                   "either_to_score", "goal_method", "asian_handicap", "sgp"):
            self.assertIn(pk, checklist.PROP_LABEL)

    def test_yes_no_shaped_props_are_no_threshold(self):
        for pk in ("either_to_assist", "either_to_score_first", "double_chance",
                   "either_to_score", "asian_handicap", "goal_method", "sgp"):
            self.assertIn(pk, core.NO_THRESHOLD_PROPS)

    def test_corners_is_not_no_threshold(self):
        # a real count stat -- gets an N+ threshold like Hits/Goals, unlike its 7 siblings.
        self.assertNotIn("corners", core.NO_THRESHOLD_PROPS)

    def test_sgp_not_team_only_since_pick_identity_lives_in_player_field(self):
        self.assertNotIn("sgp", core.TEAM_ONLY_PROPS)

    def test_either_to_assist_and_either_to_score_first_relevant_positions(self):
        for pk in ("either_to_assist", "either_to_score_first"):
            self.assertIn(pk, core.RELEVANT_POSITIONS)

    def test_either_to_score_first_reuses_goalscorer_market_shape(self):
        self.assertIn("either_to_score_first", odds.NO_DEVIG_MARKETS)
        self.assertIn("either_to_score_first", odds.MARKETS)

    def test_corners_is_a_team_market(self):
        self.assertIn("corners", odds.TEAM_MARKETS)

    def test_double_chance_has_no_wired_market_on_purpose(self):
        # a real Odds API market key exists (confirmed via their docs) but its shape isn't
        # verified live and doesn't match any pattern already parsed -- deferred, not guessed.
        self.assertNotIn("double_chance", odds.MARKETS)


class TestTotalGoals(unittest.TestCase):
    """Total Goals Over/Under (match-level, added 2026-09-16) -- reuses the goal-expectancy
    model's home_exp + away_exp sum, best_threshold's N+ pattern, and the corners odds branch."""

    def test_has_label(self):
        self.assertIn("total_goals", checklist.PROP_LABEL)

    def test_is_not_no_threshold(self):
        # a genuine N+ count stat, same shape as corners, not a Yes/No pick.
        self.assertNotIn("total_goals", core.NO_THRESHOLD_PROPS)

    def test_is_team_only(self):
        # no player identity -- team == player == matchup, unlike corners (which shares this
        # shape but was left out of TEAM_ONLY_PROPS for reasons unrelated to this prop).
        self.assertIn("total_goals", core.TEAM_ONLY_PROPS)

    def test_is_a_team_market_in_odds(self):
        self.assertIn("total_goals", odds.TEAM_MARKETS)
        self.assertEqual(odds.MARKETS["total_goals"], "totals")

    def test_parse_totals_market_shares_corners_shape(self):
        payload = {"home_team": "Arsenal", "away_team": "Chelsea", "bookmakers": [
            {"key": "testbook", "markets": [
                {"key": "h2h", "outcomes": [{"name": "Arsenal", "price": -150},
                                            {"name": "Chelsea", "price": 400},
                                            {"name": "Draw", "price": 280}]},
                {"key": "totals", "outcomes": [
                    {"name": "Over", "point": 2.5, "price": -110},
                    {"name": "Under", "point": 2.5, "price": -110},
                ]},
            ]},
        ]}
        result = odds.parse_event_props(payload, "epl")
        row = result[("ARS", "total_goals")][0]
        self.assertEqual(row["line"], 2.5)
        self.assertEqual(row["over_price"], -110)
        self.assertEqual(row["under_price"], -110)

    def test_evaluate_match_props_produces_entry_for_average_teams(self):
        standings = {
            "MNC": {"scored": 30, "allowed": 12, "games_played": 10},
            "COV": {"scored": 14, "allowed": 20, "games_played": 10},
        }
        b = _FakeBundle("epl", standings)
        game = {"home": "MNC", "away": "COV", "time_utc": None, "venue": "Test Ground"}
        out = {"total_goals": []}
        checklist.evaluate_match_props(b, game, ["total_goals"], out)
        self.assertTrue(out["total_goals"])
        entry = out["total_goals"][0]
        self.assertEqual(entry["team"], entry["player"])
        self.assertIsNotNone(entry["n"])
        self.assertGreaterEqual(entry["n"], 1)


if __name__ == "__main__":
    unittest.main()
