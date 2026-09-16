"""
Run:  python -m unittest discover -s tests -t . -p 'test_*.py' -v

Skeleton coverage for the NHL module's pure parsing/normalization/model logic -- offline, no
network, no fixture files (same pattern as tests/nfl/, tests/cfb/, tests/soccer/). Payloads
below are minimal hand-built JSON/HTML matching the REAL shapes verified live against
api-web.nhle.com and rotowire.com/hockey during this build -- not captured real responses,
but not guessed either. Player names are synthetic placeholders; team codes are real.
"""
import unittest

from common import scoring
from sports.nhl import checklist, core, injuries, nhl_api, odds
from sports.nhl import teams as nhl_teams


class TestTeamNormalization(unittest.TestCase):
    def test_abbr_and_full_name_resolve(self):
        self.assertEqual(nhl_teams.norm_team("TOR"), "TOR")
        self.assertEqual(nhl_teams.norm_team("Toronto Maple Leafs"), "TOR")

    def test_nickname_resolves(self):
        self.assertEqual(nhl_teams.norm_team("Maple Leafs"), "TOR")

    def test_alias_collapses(self):
        self.assertEqual(nhl_teams.norm_team("VEG"), "VGK")
        self.assertEqual(nhl_teams.norm_team("TB"), "TBL")

    def test_unknown_team_raises(self):
        with self.assertRaises(ValueError):
            nhl_teams.norm_team("Not A Real Team")

    def test_every_team_has_a_team_id(self):
        for abbr in nhl_teams.FULL_NAMES:
            self.assertIsInstance(nhl_teams.team_id(abbr), int, abbr)

    def test_all_32_teams_present(self):
        self.assertEqual(len(nhl_teams.FULL_NAMES), 32)
        self.assertEqual(len(nhl_teams.NHL_TEAM_ID), 32)

    def test_ari_is_not_aliased_to_uta(self):
        # UTA is the relocated Arizona franchise -- ARI is retired, not a live alias for it
        # (see teams.py's CANONICAL comment on why treating it as one would be wrong).
        with self.assertRaises(ValueError):
            nhl_teams.norm_team("ARI")


class TestScheduleParsing(unittest.TestCase):
    def _payload(self, date_str, games):
        return {"gameWeek": [{"date": date_str, "games": games}]}

    def test_parses_real_shape(self):
        payload = self._payload("2026-04-15", [{
            "id": 2025021301, "gameType": 2, "gameState": "OFF",
            "awayTeam": {"abbrev": "DAL"}, "homeTeam": {"abbrev": "BUF"},
            "venue": {"default": "KeyBank Center"}, "startTimeUTC": "2026-04-15T23:00:00Z",
        }])
        games = nhl_api.parse_schedule(payload, "2026-04-15")
        self.assertEqual(len(games), 1)
        g = games[0]
        self.assertEqual(g["home"], "BUF")
        self.assertEqual(g["away"], "DAL")
        self.assertTrue(g["completed"])
        self.assertEqual(g["venue"], "KeyBank Center")

    def test_only_matching_date_returned(self):
        payload = {"gameWeek": [
            {"date": "2026-04-14", "games": [{"id": 1, "gameType": 2, "gameState": "FINAL",
                                               "awayTeam": {"abbrev": "TOR"}, "homeTeam": {"abbrev": "OTT"}}]},
            {"date": "2026-04-15", "games": [{"id": 2, "gameType": 2, "gameState": "FINAL",
                                               "awayTeam": {"abbrev": "DAL"}, "homeTeam": {"abbrev": "BUF"}}]},
        ]}
        games = nhl_api.parse_schedule(payload, "2026-04-15")
        self.assertEqual(len(games), 1)
        self.assertEqual(games[0]["home"], "BUF")

    def test_malformed_team_skipped(self):
        payload = self._payload("2026-04-15", [{
            "id": 1, "gameType": 2, "gameState": "FINAL",
            "awayTeam": {"abbrev": "NOT_REAL"}, "homeTeam": {"abbrev": "BUF"},
        }])
        self.assertEqual(nhl_api.parse_schedule(payload, "2026-04-15"), [])


class TestRosterParsing(unittest.TestCase):
    def test_already_bucketed_forwards_defensemen_goalies(self):
        # NHL.com's own roster endpoint groups by forwards/defensemen/goalies directly --
        # no flatten-and-classify logic needed (unlike ESPN's C/LW/RW/D/G shape every other
        # sport this project has needed to reconcile would require).
        payload = {
            "forwards": [{"id": 1, "firstName": {"default": "Test"}, "lastName": {"default": "Forward"}, "positionCode": "C"}],
            "defensemen": [{"id": 2, "firstName": {"default": "Test"}, "lastName": {"default": "Defender"}, "positionCode": "D"}],
            "goalies": [{"id": 3, "firstName": {"default": "Test"}, "lastName": {"default": "Goalie"}, "positionCode": "G"}],
        }
        rows = nhl_api.parse_roster(payload)
        buckets = {r["player_id"]: r["bucket"] for r in rows}
        self.assertEqual(buckets, {1: "F", 2: "D", 3: "G"})
        names = {r["player_id"]: r["name"] for r in rows}
        self.assertEqual(names[1], "Test Forward")


class TestClubStatsParsing(unittest.TestCase):
    def test_skater_fields_extracted(self):
        payload = {"skaters": [{
            "playerId": 111, "gamesPlayed": 66, "goals": 11, "assists": 18, "points": 29,
            "shots": 92,
        }], "goalies": []}
        result = nhl_api.parse_club_stats(payload)
        self.assertEqual(result["skaters"][111],
                          {"games": 66, "goals": 11, "assists": 18, "points": 29, "shots": 92})

    def test_goalie_fields_extracted(self):
        payload = {"skaters": [], "goalies": [{
            "playerId": 222, "gamesPlayed": 26, "gamesStarted": 25, "wins": 10, "losses": 10,
            "overtimeLosses": 3, "goalsAgainst": 76, "goalsAgainstAverage": 3.282347,
            "shotsAgainst": 708, "saves": 632, "savePercentage": 0.892655, "shutouts": 0,
        }]}
        result = nhl_api.parse_club_stats(payload)
        g = result["goalies"][222]
        self.assertEqual(g["games_started"], 25)
        self.assertEqual(g["saves"], 632)
        self.assertEqual(g["shots_against"], 708)
        self.assertAlmostEqual(g["save_pct"], 0.892655)

    def test_no_false_friend_shots_field(self):
        # There is no ESPN-style "shootoutGoals labeled SOG" landmine on this API at all --
        # this test just confirms the parser reads the real "shots" field name directly,
        # documenting that the false-friend risk this project hit with ESPN's hockey data
        # simply doesn't exist on NHL.com's own API (see nhl_api.py's module docstring).
        payload = {"skaters": [{"playerId": 1, "gamesPlayed": 10, "goals": 1, "assists": 1,
                                 "points": 2, "shots": 20}], "goalies": []}
        self.assertEqual(nhl_api.parse_club_stats(payload)["skaters"][1]["shots"], 20)


class TestBoxscoreBlockedShots(unittest.TestCase):
    def test_extracts_both_teams_forwards_and_defense(self):
        payload = {"playerByGameStats": {
            "awayTeam": {"forwards": [{"playerId": 1, "blockedShots": 2}],
                         "defense": [{"playerId": 2, "blockedShots": 3}]},
            "homeTeam": {"forwards": [{"playerId": 3, "blockedShots": 0}],
                         "defense": [{"playerId": 4, "blockedShots": 5}]},
        }}
        result = nhl_api.parse_boxscore_blocked_shots(payload)
        self.assertEqual(result, {1: 2, 2: 3, 3: 0, 4: 5})

    def test_empty_payload_returns_empty_dict(self):
        self.assertEqual(nhl_api.parse_boxscore_blocked_shots({}), {})


class TestGoalShotTypeParsing(unittest.TestCase):
    def test_extracts_shot_types_from_goal_plays_only(self):
        payload = {"plays": [
            {"typeDescKey": "faceoff"},
            {"typeDescKey": "goal", "details": {"shotType": "wrist"}},
            {"typeDescKey": "penalty"},
            {"typeDescKey": "goal", "details": {"shotType": "deflected"}},
        ]}
        self.assertEqual(nhl_api.parse_game_goal_shot_types(payload), ["wrist", "deflected"])

    def test_no_goals_returns_empty_list(self):
        payload = {"plays": [{"typeDescKey": "faceoff"}, {"typeDescKey": "hit"}]}
        self.assertEqual(nhl_api.parse_game_goal_shot_types(payload), [])

    def test_goal_method_probs_sum_to_one(self):
        counts = {"wrist": 6, "slap": 2, "snap": 1, "deflected": 1}
        probs = core.goal_method_probs(counts)
        self.assertAlmostEqual(sum(probs.values()), 1.0)
        self.assertAlmostEqual(probs["wrist"], 0.6)

    def test_goal_method_probs_none_when_empty(self):
        self.assertIsNone(core.goal_method_probs({}))


class TestStandingsParsing(unittest.TestCase):
    def test_real_fields_extracted(self):
        payload = {"standings": [{"teamAbbrev": {"default": "COL"}, "wins": 50, "losses": 20,
                                   "goalFor": 279, "goalAgainst": 226, "gamesPlayed": 82}]}
        result = nhl_api.parse_standings(payload)
        self.assertEqual(result["COL"], {"wins": 50, "losses": 20, "scored": 279,
                                          "allowed": 226, "games_played": 82})

    def test_unknown_team_skipped(self):
        payload = {"standings": [{"teamAbbrev": {"default": "XXX"}, "wins": 1, "losses": 1,
                                   "goalFor": 1, "goalAgainst": 1, "gamesPlayed": 2}]}
        self.assertEqual(nhl_api.parse_standings(payload), {})


class TestOddsMarkets(unittest.TestCase):
    def test_goalscorer_is_yesno(self):
        self.assertIn("goalscorer", odds.YESNO_MARKETS)
        self.assertIn("goalscorer", odds.MARKETS)

    def test_ml_is_team_market(self):
        self.assertIn("ml", odds.TEAM_MARKETS)

    def test_parse_h2h_produces_two_team_entries(self):
        payload = {"bookmakers": [{"key": "testbook", "markets": [{"key": "h2h", "outcomes": [
            {"name": "Dallas Stars", "price": -150}, {"name": "Buffalo Sabres", "price": 130},
        ]}]}]}
        result = odds.parse_event_props(payload)
        self.assertIn(("DAL", "ml"), result)
        self.assertIn(("BUF", "ml"), result)
        self.assertEqual(result[("DAL", "ml")][0]["yes_price"], -150)

    def test_parse_goals_over_under(self):
        payload = {"bookmakers": [{"key": "testbook", "markets": [{"key": "player_goals", "outcomes": [
            {"description": "Test Player", "name": "Over", "point": 0.5, "price": 120},
            {"description": "Test Player", "name": "Under", "point": 0.5, "price": -150},
        ]}]}]}
        result = odds.parse_event_props(payload)
        keys = [k for k in result if k[1] == "goals"]
        self.assertEqual(len(keys), 1)
        row = result[keys[0]][0]
        self.assertEqual(row["over_price"], 120)
        self.assertEqual(row["under_price"], -150)

    def test_parse_goalscorer_yes_only_one_sided(self):
        # if the real market turns out one-sided (no "No" outcome at all -- unverified for
        # NHL, see odds.py's module docstring), the parser must still produce a usable
        # {yes_price: ...} row with no KeyError, not require both sides to exist.
        payload = {"bookmakers": [{"key": "testbook", "markets": [{"key": "player_goal_scorer_anytime", "outcomes": [
            {"description": "Test Player", "name": "Yes", "price": 150},
        ]}]}]}
        result = odds.parse_event_props(payload)
        keys = [k for k in result if k[1] == "goalscorer"]
        self.assertEqual(len(keys), 1)
        row = result[keys[0]][0]
        self.assertEqual(row["yes_price"], 150)
        self.assertIsNone(row.get("no_price"))


class TestInjuryPhraseMatching(unittest.TestCase):
    def _html(self, headline, inj="Upper Body", news=""):
        return (
            '<div class="news-update is-injured">'
            '<div class="news-update__top">'
            '<img class="news-update__logo" src="x.png" alt="PHI">'
            '<div class="news-update__playerhead">'
            '<a class="news-update__player-link" href="/x">Test Player</a>'
            f'<a target="_blank" class="news-update__headline" href="/y">{headline}</a>'
            '</div></div>'
            f'<div class="news-update__meta"><div><b class="news-update__pos">RW</b>Philadelphia Flyers</div>'
            f'<div class="news-update__inj">{inj}</div></div>'
            '<div class="news-update__main"><div class="news-update__timestamp">September 15, 2026</div>'
            f'<div class="news-update__news">{news}</div></div></div>'
        )

    def test_ruled_out_blocks(self):
        rows = injuries.parse_rotowire_injuries(self._html("Ruled out for Thursday's game"))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["team"], "PHI")

    def test_day_to_day_does_not_block(self):
        rows = injuries.parse_rotowire_injuries(self._html("Considered day-to-day"))
        self.assertEqual(rows, [])

    def test_placed_on_ltir_blocks(self):
        rows = injuries.parse_rotowire_injuries(self._html("Placed on LTIR with knee injury"))
        self.assertEqual(len(rows), 1)

    def test_team_resolved_via_logo_alt_not_text(self):
        # real markup has the team name as plain text, not a linked abbreviation -- team
        # resolution must come from the logo's alt attribute (see injuries.py's docstring).
        rows = injuries.parse_rotowire_injuries(self._html("Out for the season"))
        self.assertEqual(rows[0]["team"], "PHI")

    def test_unknown_logo_code_skipped(self):
        html = self._html("Out for the season").replace('alt="PHI"', 'alt="ZZZ"')
        self.assertEqual(injuries.parse_rotowire_injuries(html), [])


class TestScoringWiring(unittest.TestCase):
    def test_all_10_props_have_labels(self):
        for pk in ("goals", "assists", "points", "shots_on_goal", "blocked_shots",
                   "power_play_points", "goalscorer", "saves", "goal_method", "ml"):
            self.assertIn(pk, checklist.PROP_LABEL)

    def test_goalscorer_ml_goal_method_are_no_threshold(self):
        for pk in ("goalscorer", "ml", "goal_method"):
            self.assertIn(pk, core.NO_THRESHOLD_PROPS)

    def test_goals_is_not_no_threshold(self):
        # a real N+ count stat, unlike goalscorer -- see core.py's module docstring on why
        # both coexist even though "goals" rarely clears the 55% N+ bar in practice (same
        # accepted mathematical property soccer's own "goals" prop already has).
        self.assertNotIn("goals", core.NO_THRESHOLD_PROPS)

    def test_only_ml_is_team_only(self):
        self.assertEqual(core.TEAM_ONLY_PROPS, {"ml"})

    def test_goalies_never_in_relevant_positions(self):
        for pk, buckets in core.RELEVANT_POSITIONS.items():
            self.assertNotIn("G", buckets, pk)

    def test_skater_tiers_are_monotonic(self):
        for tier_fn in (core.goals_tier, core.assists_tier, core.points_tier, core.shots_tier,
                        core.blocked_shots_tier, core.power_play_points_tier, core.saves_tier):
            order = {"Modest": 0, "Average": 1, "Above Average": 2, "Strong": 3, "Elite": 4}
            rates = [0.01, 0.3, 0.6, 1.0, 5.0, 40.0]
            tiers = [tier_fn(r) for r in rates]
            self.assertEqual(sorted(tiers, key=order.get), tiers, tier_fn.__name__)

    def test_ml_tier_matches_scoring_verdict_shape(self):
        # sanity-check the shared scoring module still buckets NHL's tiers the same way
        # every other sport's do. Elite alone (total=2, the stubbed home-ice factor is
        # always 0) tops out at "Consider", never "Strong Play" -- same documented
        # limitation NFL's/CFB's own moneyline has without a second real factor.
        total, verd = scoring.score("Elite", 0)
        self.assertEqual(verd, "Consider")
        total, verd = scoring.score("Average", 0)
        self.assertEqual(verd, "Pass")


class TestHeadToHead(unittest.TestCase):
    def test_filters_to_opponent_and_completed_games(self):
        payload = {"games": [
            {"gameType": 2, "gameState": "OFF", "gameDate": "2026-01-10",
             "awayTeam": {"abbrev": "DAL", "score": 3}, "homeTeam": {"abbrev": "BUF", "score": 2}},
            {"gameType": 2, "gameState": "OFF", "gameDate": "2026-02-05",
             "awayTeam": {"abbrev": "DAL", "score": 1}, "homeTeam": {"abbrev": "TOR", "score": 4}},
            {"gameType": 1, "gameState": "OFF", "gameDate": "2026-09-20",
             "awayTeam": {"abbrev": "DAL", "score": 5}, "homeTeam": {"abbrev": "BUF", "score": 1}},
        ]}
        rows = nhl_api.parse_head_to_head(payload, "BUF", limit=5)
        self.assertEqual(len(rows), 1)  # preseason game (gameType 1) excluded
        self.assertEqual(rows[0]["date"], "2026-01-10")
        self.assertEqual(rows[0]["winner"], "away")


if __name__ == "__main__":
    unittest.main()
