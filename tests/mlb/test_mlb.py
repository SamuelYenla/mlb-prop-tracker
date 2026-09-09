"""
Run:  python -m unittest discover -s tests -p 'test_*.py' -v
Every test here encodes a bug that actually happened in the original build.
"""
import json
import unittest
from pathlib import Path

from common.poisson import best_threshold, edge, model_over_prob, poisson_p_at_least
from common.scoring import score
from sports.mlb import core, injuries, mlb_api, odds, statcast
from sports.mlb import teams as mlb_teams

FIX = Path(__file__).parent / "fixtures"


class TestTeamNormalization(unittest.TestCase):
    def test_all_aliases_collapse(self):
        # WSH/WSN and SD/SDP mismatches silently dropped players in the original build
        for alias, canon in [("WSH", "WSN"), ("WSN", "WSN"), ("SD", "SDP"), ("TB", "TBR"), ("KC", "KCR"),
                             ("CWS", "CHW"), ("SF", "SFG"), ("AZ", "ARI"), ("OAK", "ATH"),
                             ("New York Yankees", "NYY"), ("Athletics", "ATH"), ("yankees", "NYY")]:
            self.assertEqual(mlb_teams.norm_team(alias), canon, alias)

    def test_unknown_raises(self):
        with self.assertRaises(ValueError):
            mlb_teams.norm_team("XYZ")


class TestInjuryGate(unittest.TestCase):
    def setUp(self):
        fg = injuries.parse_fangraphs_injury_html((FIX / "injuries.html").read_text())
        rosters = {f.stem.split("_", 1)[1]: mlb_api.parse_roster(json.loads(f.read_text()))
                   for f in FIX.glob("roster_*.json")}
        self.gate = injuries.gate_from_rows(fg, rosters)

    def test_blocks_from_both_sources(self):
        r = self.gate.check("Nick Kurtz", "ATH")
        self.assertTrue(r["blocked"])
        self.assertIn("fangraphs", r["sources"])
        self.assertIn("mlb_api", r["sources"])

    def test_blocks_from_roster_only(self):
        # Soderstrom is on the MLB roster fixture as D60 -- must block even if FanGraphs lagged
        gate = injuries.gate_from_rows([], {"ATH": mlb_api.parse_roster(json.loads((FIX / "roster_ATH.json").read_text()))})
        self.assertTrue(gate.check("Tyler Soderstrom", "ATH")["blocked"])

    def test_blocks_from_fangraphs_only(self):
        gate = injuries.gate_from_rows(injuries.parse_fangraphs_injury_html((FIX / "injuries.html").read_text()), {})
        self.assertTrue(gate.check("Aaron Judge", "NYY")["blocked"])

    def test_active_passes(self):
        self.assertFalse(self.gate.check("Lawrence Butler", "ATH")["blocked"])
        self.assertFalse(self.gate.check("Luis Garcia", "NYY")["blocked"])  # no accent, no Jr. -- still matches

    def test_alias_team_still_gates(self):
        self.assertTrue(self.gate.check("Nick Kurtz", "OAK")["blocked"])

    def test_empty_gate_refuses(self):
        # A gate with no data from either source must refuse to exist -- never silently pass everyone
        with self.assertRaises(RuntimeError):
            injuries.gate_from_rows([], {})


class TestParsers(unittest.TestCase):
    def test_schedule(self):
        games = mlb_api.parse_schedule(json.loads((FIX / "schedule.json").read_text()))
        self.assertEqual(len(games), 2)
        self.assertEqual(games[0]["home"], "TEX")
        self.assertEqual(games[0]["home_sp"], "MacKenzie Gore")

    def test_hitting_columns(self):
        rows = mlb_api.parse_hitting_stats(json.loads((FIX / "hitting.json").read_text()))
        r = next(x for x in rows if x["Player"] == "Luis García Jr.")
        self.assertEqual(r["Team"], "NYY")
        self.assertEqual(r["HR"], 28)
        self.assertAlmostEqual(r["AVG"], 0.288)

    def test_ip_notation(self):
        self.assertAlmostEqual(mlb_api.ip_to_innings("149.1"), 149 + 1 / 3)
        self.assertAlmostEqual(mlb_api.ip_to_innings("70.0"), 70.0)

    def test_statcast_shares(self):
        p = statcast.parse_hr_profile((FIX / "statcast.csv").read_text())
        self.assertEqual(p["hr_count"], 10)
        self.assertAlmostEqual(p["laser_share"], 0.6)     # 6 of 10 >= 105 mph
        self.assertAlmostEqual(p["moonshot_share"], 0.6)  # 6 of 10 >= 400 ft
        self.assertFalse(p["low_sample"])

    def test_statcast_missing_columns_is_safe(self):
        p = statcast.parse_hr_profile("a,b\n1,2\n")
        self.assertIsNone(p["laser_share"])
        self.assertTrue(p["low_sample"])

    def test_odds_consensus_and_vig(self):
        from common.names import norm_name
        props = odds.parse_event_props(json.loads((FIX / "odds_props.json").read_text()))
        q = props[(norm_name("Luis Garcia Jr."), "hits")]
        self.assertEqual(len(q), 2)  # two books
        c = odds.consensus_line(q)
        self.assertEqual(c["line"], 0.5)
        self.assertTrue(0.55 < c["fair_over_prob"] < 0.62)

    def test_weather_factor(self):
        from common.weather import parse_at_time, weather_factor
        payload = json.loads((FIX / "weather.json").read_text())
        cond = parse_at_time(payload, "2026-09-01T19:00")
        f, note = weather_factor(mlb_teams.venue_for("LAA"), cond)
        self.assertEqual(f, 1)
        self.assertIn("OUT", note)
        f2, _ = weather_factor(mlb_teams.venue_for("TEX"), cond)  # retractable -> neutral regardless
        self.assertEqual(f2, 0)


class TestScoringReproducesVerifiedResults(unittest.TestCase):
    """These totals were hand-verified against the live 9/1/2026 slate before this code existed."""

    def test_garcia_hits_without_form(self):
        # Strong tier(+1) + platoon L vs RHP(+1) + Rodriguez 6.03 ERA(+1) + Angel Stadium(0) + weather(0)
        total, v = score(core.hits_tier(126 / 126), 1, core.pitcher_vuln_from_era(6.03), 0, 0)
        self.assertEqual((total, v), (3, "Consider"))

    def test_ohtani_hrr_vs_cole_style_arm(self):
        # Elite(+2) + platoon(+1) + quality arm(-1) + Dodger Stadium(-1) + 0 = 1 Consider
        total, v = score(core.hrr_tier((138 + 86 + 80) / 126), 1, core.pitcher_vuln_from_era(3.19), -1, 0)
        self.assertEqual((total, v), (1, "Consider"))

    def test_pitcher_vuln_margin_is_explicit(self):
        # Rule: +/-1 only when ERA is >= 0.35 runs from the 4.16 league average; otherwise 0.
        # McGreevy (3.86) and Gore (4.40) were hand-scored +/-1 in the original build; the code
        # deliberately calls both "middling" so one consistent rule replaces case-by-case judgment.
        self.assertEqual(core.pitcher_vuln_from_era(3.86), 0)
        self.assertEqual(core.pitcher_vuln_from_era(4.40), 0)
        self.assertEqual(core.pitcher_vuln_from_era(3.71), -1)
        self.assertEqual(core.pitcher_vuln_from_era(6.03), 1)
        self.assertEqual(core.pitcher_vuln_from_era(2.50), -1)

    def test_trout_vs_cole_passes(self):
        total, v = score(core.hits_tier(101 / 117), -1, core.pitcher_vuln_from_era(3.19), 0, 0)
        self.assertEqual(v, "Pass")

    def test_thresholds(self):
        self.assertEqual(best_threshold(1.0)[0], 1)          # ~63% for 1+
        self.assertEqual(best_threshold(2.17)[0], 2)         # H+R+RBI 2+ at ~64%
        self.assertIsNone(best_threshold(0.5))               # 39% -- nothing clears 55%

    def test_form_key_regression(self):
        # The bug: 'hits' looked up 'HITS' in logs keyed 'H' and scored a hot hitter -1.
        log = [{"H": 2, "R": 1, "RBI": 1, "HR": 0, "AB": 4}] * 10
        self.assertEqual(core.recent_form_factor(log, "hits", 1.0), 1)
        self.assertEqual(core.recent_form_factor(log, "hrr", 2.17), 1)
        cold = [{"H": 0, "R": 0, "RBI": 0, "HR": 0, "AB": 4}] * 10
        self.assertEqual(core.recent_form_factor(cold, "hits", 1.0), -1)

    def test_edge_math(self):
        e = edge(2.17, 1.5, 0.51)
        self.assertGreater(e["edge_pts"], 10)
        self.assertAlmostEqual(model_over_prob(1.0, 0.5), poisson_p_at_least(1.0, 1))

    def test_k_tier_and_opp_vuln(self):
        self.assertEqual(core.k_tier(165 / 28), "Above Average")
        self.assertEqual(core.opp_k_vuln_from_team_k_pct(25.3), 1)   # CIN
        self.assertEqual(core.opp_k_vuln_from_team_k_pct(18.6), -1)  # TBR


class TestDbacksAlias(unittest.TestCase):
    def test_dbacks_nickname_resolves(self):
        # MLB Stats API's standings endpoint returns Arizona's nickname as "D-backs", not
        # "Diamondbacks" -- found live during the moneyline build, same bug class as the
        # WSH/SD/TB/KC mismatches above (hard rule 3).
        self.assertEqual(mlb_teams.norm_team("D-backs"), "ARI")


class TestOddsMarkets(unittest.TestCase):
    def test_ml_is_a_team_market(self):
        self.assertIn("ml", odds.TEAM_MARKETS)
        self.assertEqual(odds.MARKETS["ml"], "h2h")

    def test_parse_h2h_produces_one_entry_per_team(self):
        payload = {"bookmakers": [{"key": "testbook", "markets": [{"key": "h2h", "outcomes": [
            {"name": "New York Yankees", "price": -200},
            {"name": "Tampa Bay Rays", "price": 170},
        ]}]}]}
        result = odds.parse_event_props(payload)
        self.assertEqual(set(result.keys()), {("NYY", "ml"), ("TBR", "ml")})
        nyy = result[("NYY", "ml")][0]
        self.assertEqual(nyy["yes_price"], -200)
        self.assertEqual(nyy["no_price"], 170)


class TestHeadToHead(unittest.TestCase):
    """mlb_api.parse_head_to_head -- real, added 2026-09-08. Not the Odds API's "h2h"
    moneyline market key tested above; this is team-vs-team game history."""

    def _game(self, date_, home, away, home_score, away_score, game_type="R", status="Final"):
        return {"officialDate": date_, "gameType": game_type, "status": {"detailedState": status},
                "teams": {"home": {"team": {"abbreviation": home}, "score": home_score},
                          "away": {"team": {"abbreviation": away}, "score": away_score}}}

    def test_filters_to_regular_season_final_games_only(self):
        payload = {"dates": [
            {"games": [self._game("2026-03-13", "NYY", "BOS", 4, 9, game_type="S")]},  # spring training
            {"games": [self._game("2026-06-14", "NYY", "BOS", 2, 8, status="Postponed")]},
            {"games": [self._game("2026-06-15", "NYY", "BOS", 5, 3)]},
        ]}
        rows = mlb_api.parse_head_to_head(payload, limit=5)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["date"], "2026-06-15")

    def test_sorts_most_recent_first_and_caps_at_limit(self):
        payload = {"dates": [
            {"games": [self._game("2026-06-14", "NYY", "BOS", 2, 8)]},
            {"games": [self._game("2026-07-20", "BOS", "NYY", 5, 3)]},
            {"games": [self._game("2026-05-01", "NYY", "BOS", 1, 1)]},
        ]}
        rows = mlb_api.parse_head_to_head(payload, limit=2)
        self.assertEqual([r["date"] for r in rows], ["2026-07-20", "2026-06-14"])

    def test_winner_computed_correctly_including_ties(self):
        payload = {"dates": [{"games": [self._game("2026-06-15", "NYY", "BOS", 3, 3)]}]}
        self.assertEqual(mlb_api.parse_head_to_head(payload, 5)[0]["winner"], "tie")
        payload2 = {"dates": [{"games": [self._game("2026-06-15", "NYY", "BOS", 5, 2)]}]}
        self.assertEqual(mlb_api.parse_head_to_head(payload2, 5)[0]["winner"], "home")


if __name__ == "__main__":
    unittest.main(verbosity=2)
