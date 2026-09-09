"""
Run:  python -m unittest discover -s tests -t . -p 'test_*.py' -v

Skeleton coverage for the NFL module's pure parsing/normalization logic -- offline, no
network, no fixture files. Payloads below are minimal hand-built JSON matching the shapes
documented in sports/nfl/espn_api.py's docstring (verified live during the 2026-09-03
build), not captured real API responses -- unlike tests/mlb/fixtures/, which are real
captures. Player names here are synthetic placeholders, not real people.
"""
import io
import unittest

import pandas as pd

from sports.nfl import core, espn_api, nflverse, odds
from sports.nfl import teams as nfl_teams


class TestTeamNormalization(unittest.TestCase):
    def test_common_aliases_collapse(self):
        for alias, canon in [("WSH", "WSH"), ("Washington Commanders", "WSH"),
                             ("LAR", "LAR"), ("LA", "LAR"), ("Los Angeles Rams", "LAR"),
                             ("Kansas City Chiefs", "KC"), ("kc", "KC")]:
            self.assertEqual(nfl_teams.norm_team(alias), canon, alias)

    def test_unknown_raises(self):
        with self.assertRaises(ValueError):
            nfl_teams.norm_team("XYZ")

    def test_every_team_has_espn_id(self):
        # a missing id here would silently break roster/injury pulls for that team
        for abbr in nfl_teams.FULL_NAMES:
            self.assertIsInstance(nfl_teams.espn_id(abbr), int)


class TestScheduleParsing(unittest.TestCase):
    def test_parses_home_away_and_skips_malformed(self):
        payload = {"events": [
            {"id": "1", "date": "2026-09-10T20:00Z", "competitions": [{
                "venue": {"fullName": "Test Stadium"},
                "competitors": [
                    {"homeAway": "home", "team": {"abbreviation": "SEA"}},
                    {"homeAway": "away", "team": {"abbreviation": "NE"}},
                ],
            }]},
            {"id": "2", "date": "2026-09-10T20:00Z", "competitions": [{"competitors": []}]},  # malformed, skipped
        ]}
        games = espn_api.parse_schedule(payload)
        self.assertEqual(len(games), 1)
        self.assertEqual(games[0]["home"], "SEA")
        self.assertEqual(games[0]["away"], "NE")
        self.assertEqual(games[0]["venue"], "Test Stadium")


class TestRosterInjuryParsing(unittest.TestCase):
    def _player(self, name, injuries=None, roster_status="active"):
        return {"id": "999", "fullName": name, "position": {"abbreviation": "WR"},
                "headshot": {"href": "https://example.invalid/x.png"},
                "status": {"type": roster_status}, "injuries": injuries or []}

    def test_out_and_ir_block_questionable_does_not(self):
        payload = {"team": {"athletes": [
            self._player("Test Out", [{"type": {"name": "INJURY_STATUS_OUT"}, "status": "Out"}]),
            self._player("Test IR", [{"type": {"name": "INJURY_STATUS_IR"}, "status": "Injured Reserve"}]),
            self._player("Test Questionable", [{"type": {"name": "INJURY_STATUS_QUESTIONABLE"}, "status": "Questionable"}]),
            self._player("Test Healthy"),
        ]}}
        rows = {r["name"]: r for r in espn_api.parse_roster(payload)}
        self.assertTrue(rows["Test Out"]["blocked"])
        self.assertTrue(rows["Test IR"]["blocked"])
        self.assertFalse(rows["Test Questionable"]["blocked"], "Questionable players routinely play -- must not be blocked")
        self.assertFalse(rows["Test Healthy"]["blocked"])

    def test_practice_squad_blocked_with_reason(self):
        payload = {"team": {"athletes": [self._player("Test PS", roster_status="practice-squad")]}}
        row = espn_api.parse_roster(payload)[0]
        self.assertTrue(row["blocked"])
        self.assertIn("Practice squad", row["block_reason"])


class TestOddsMarkets(unittest.TestCase):
    def test_anytime_td_is_yesno_not_a_line_market(self):
        self.assertIn("anytime_td", odds.YESNO_MARKETS)
        self.assertIn("anytime_td", odds.MARKETS)
        for key in odds.MARKETS:
            if key != "anytime_td":
                self.assertNotIn(key, odds.YESNO_MARKETS)

    def test_ml_is_a_team_market(self):
        self.assertIn("ml", odds.TEAM_MARKETS)
        self.assertEqual(odds.MARKETS["ml"], "h2h")

    def test_parse_h2h_produces_one_entry_per_team(self):
        # h2h outcomes are named by TEAM (no description/point/yes-no label at all) --
        # structurally different from every other market this module parses.
        payload = {"bookmakers": [{"key": "testbook", "markets": [{"key": "h2h", "outcomes": [
            {"name": "Seattle Seahawks", "price": -150},
            {"name": "New England Patriots", "price": 130},
        ]}]}]}
        result = odds.parse_event_props(payload)
        self.assertEqual(set(result.keys()), {("SEA", "ml"), ("NE", "ml")})
        sea = result[("SEA", "ml")][0]
        self.assertEqual(sea["yes_price"], -150)
        self.assertEqual(sea["no_price"], 130)


class TestNflverseEpa(unittest.TestCase):
    """Synthetic play-by-play rows matching sports/nfl/nflverse.py's PBP_COLUMNS shape
    (verified live against real nflverse data during the 2026-09-07 build, not a captured
    fixture). Team/player codes are placeholders, not real people/teams."""

    def _pbp(self, rows):
        return pd.DataFrame(rows)

    def test_aggregate_epa_computes_league_avg_defense_and_player_weekly(self):
        rows = [
            # pass plays: QB1 passing to WR1
            {"season": 2099, "week": 1, "season_type": "REG", "posteam": "TMA", "defteam": "TMB",
             "play_type": "pass", "epa": 0.5, "passer_player_id": "00-QB1", "rusher_player_id": None, "receiver_player_id": "00-WR1"},
            {"season": 2099, "week": 1, "season_type": "REG", "posteam": "TMA", "defteam": "TMB",
             "play_type": "pass", "epa": 0.3, "passer_player_id": "00-QB1", "rusher_player_id": None, "receiver_player_id": "00-WR1"},
            {"season": 2099, "week": 2, "season_type": "REG", "posteam": "TMA", "defteam": "TMC",
             "play_type": "pass", "epa": -0.2, "passer_player_id": "00-QB1", "rusher_player_id": None, "receiver_player_id": "00-WR1"},
            {"season": 2099, "week": 3, "season_type": "REG", "posteam": "TMA", "defteam": "TMB",
             "play_type": "pass", "epa": 0.4, "passer_player_id": "00-QB1", "rusher_player_id": None, "receiver_player_id": "00-WR1"},
            # run plays: RB1 rushing
            {"season": 2099, "week": 1, "season_type": "REG", "posteam": "TMA", "defteam": "TMB",
             "play_type": "run", "epa": 0.1, "passer_player_id": None, "rusher_player_id": "00-RB1", "receiver_player_id": None},
            {"season": 2099, "week": 2, "season_type": "REG", "posteam": "TMA", "defteam": "TMC",
             "play_type": "run", "epa": -0.1, "passer_player_id": None, "rusher_player_id": "00-RB1", "receiver_player_id": None},
            {"season": 2099, "week": 3, "season_type": "REG", "posteam": "TMA", "defteam": "TMB",
             "play_type": "run", "epa": 0.2, "passer_player_id": None, "rusher_player_id": "00-RB1", "receiver_player_id": None},
        ]
        crosswalk = {"00-QB1": "1001", "00-RB1": "1002", "00-WR1": "1003"}
        ctx = nflverse.aggregate_epa(self._pbp(rows), crosswalk)

        self.assertAlmostEqual(ctx["league_avg"]["passing"], 0.25)  # (0.5+0.3-0.2+0.4)/4
        self.assertAlmostEqual(ctx["league_avg"]["receiving"], 0.25)  # same pass rows, league/defense level
        self.assertAlmostEqual(ctx["league_avg"]["rushing"], 0.2 / 3)  # (0.1-0.1+0.2)/3

        self.assertAlmostEqual(ctx["defense"]["TMB"]["passing"], 0.4)  # mean(0.5, 0.3, 0.4)
        self.assertAlmostEqual(ctx["defense"]["TMC"]["passing"], -0.2)
        self.assertAlmostEqual(ctx["defense"]["TMB"]["rushing"], 0.15)  # mean(0.1, 0.2)
        self.assertAlmostEqual(ctx["defense"]["TMC"]["rushing"], -0.1)

        qb_weekly = {w["week"]: w["passing"] for w in ctx["player_weekly"]["1001"]}
        self.assertAlmostEqual(qb_weekly[1], 0.4)  # mean(0.5, 0.3)
        self.assertAlmostEqual(qb_weekly[2], -0.2)
        self.assertAlmostEqual(qb_weekly[3], 0.4)

        wr_weekly = {w["week"]: w["receiving"] for w in ctx["player_weekly"]["1003"]}
        self.assertEqual(wr_weekly, qb_weekly)  # same rows, receiver side

        rb_weekly = {w["week"]: w["rushing"] for w in ctx["player_weekly"]["1002"]}
        self.assertAlmostEqual(rb_weekly[1], 0.1)
        self.assertAlmostEqual(rb_weekly[2], -0.1)
        self.assertAlmostEqual(rb_weekly[3], 0.2)

    def test_player_with_no_espn_id_crosswalk_is_dropped_not_crashed(self):
        rows = [{"season": 2099, "week": 1, "season_type": "REG", "posteam": "TMA", "defteam": "TMB",
                 "play_type": "run", "epa": 0.2, "passer_player_id": None,
                 "rusher_player_id": "00-UNMAPPED", "receiver_player_id": None}]
        ctx = nflverse.aggregate_epa(self._pbp(rows), crosswalk={})  # empty crosswalk -- no espn_id known
        self.assertEqual(ctx["player_weekly"], {})
        self.assertIn("TMB", ctx["defense"])  # team-level aggregation doesn't need the crosswalk at all

    def test_empty_pbp_returns_empty_context_not_crash(self):
        empty = self._pbp([])
        for col in nflverse.PBP_COLUMNS:
            if col not in empty.columns:
                empty[col] = []
        ctx = nflverse.aggregate_epa(empty, crosswalk={})
        self.assertEqual(ctx, {"league_avg": {}, "defense_std": {}, "defense": {}, "player_weekly": {}})


class TestEpaFactors(unittest.TestCase):
    """core.opponent_vuln/recent_form_factor bucketing, at the real 2025-season-observed
    z-score threshold (0.5 std) documented in core.py."""

    def test_opponent_vuln_neutral_when_data_missing(self):
        self.assertEqual(core.opponent_vuln(None, 0.02, 0.12), 0)
        self.assertEqual(core.opponent_vuln(0.1, None, 0.12), 0)
        self.assertEqual(core.opponent_vuln(0.1, 0.02, None), 0)
        self.assertEqual(core.opponent_vuln(0.1, 0.02, 0.0), 0)  # zero std -- can't divide

    def test_opponent_vuln_buckets_vulnerable_and_tough_defenses(self):
        league_avg, std = 0.02, 0.12
        self.assertEqual(core.opponent_vuln(league_avg + 0.5 * std, league_avg, std), 1)   # vulnerable defense
        self.assertEqual(core.opponent_vuln(league_avg - 0.5 * std, league_avg, std), -1)  # tough defense
        self.assertEqual(core.opponent_vuln(league_avg + 0.1 * std, league_avg, std), 0)   # within noise

    def test_recent_form_neutral_when_data_missing(self):
        self.assertEqual(core.recent_form_factor(None, "passing", 0.3, 0.12), 0)
        self.assertEqual(core.recent_form_factor([], "passing", 0.3, 0.12), 0)
        self.assertEqual(core.recent_form_factor([{"week": 1, "passing": 0.3}], "passing", None, 0.12), 0)

    def test_recent_form_uses_only_last_three_weeks(self):
        # weeks 1-2 are cold, but only the last 3 (3,4,5) should count -- all hot
        weekly = [{"week": 1, "passing": -1.0}, {"week": 2, "passing": -1.0},
                  {"week": 3, "passing": 0.5}, {"week": 4, "passing": 0.5}, {"week": 5, "passing": 0.5}]
        self.assertEqual(core.recent_form_factor(weekly, "passing", season_avg_epa=0.0, epa_std=0.12), 1)

    def test_recent_form_skips_weeks_with_no_data_for_category(self):
        weekly = [{"week": 1, "passing": 0.5, "rushing": None},
                  {"week": 2, "passing": None, "rushing": 0.3},
                  {"week": 3, "passing": 0.6, "rushing": None}]
        # rushing category: only week 2 has a value -- must not crash on the None entries
        self.assertEqual(core.recent_form_factor(weekly, "rushing", season_avg_epa=0.0, epa_std=0.12), 1)


class TestHeadToHead(unittest.TestCase):
    """espn_api.parse_head_to_head -- real, added 2026-09-08."""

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
            self._event("2026-09-07T20:00Z", "SEA", "NE", 26, 20),
            self._event("2026-09-14T20:00Z", "SEA", "ARI", 30, 10),  # different opponent
            self._event("2026-09-21T20:00Z", "SEA", "NE", 17, 24, completed=False),  # not final yet
        ]}
        rows = espn_api.parse_head_to_head(payload, "NE", limit=5)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["date"], "2026-09-07")

    def test_winner_and_sort_order(self):
        payload = {"events": [
            self._event("2026-09-07T20:00Z", "SEA", "NE", 26, 20),
            self._event("2020-09-21T20:00Z", "SEA", "NE", 35, 30),
        ]}
        rows = espn_api.parse_head_to_head(payload, "NE", limit=5)
        self.assertEqual([r["date"] for r in rows], ["2026-09-07", "2020-09-21"])
        self.assertEqual(rows[0]["winner"], "home")


if __name__ == "__main__":
    unittest.main()
