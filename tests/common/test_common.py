"""Tests for the sport-agnostic common/ layer: pure math, no network, no sport data."""
import unittest

from common import normal_model, odds_math, scoring
from common.names import norm_name
from common.poisson import best_threshold, edge, model_over_prob, poisson_p_at_least
from common.team_rating import log5, pythagorean_win_pct
from common.weather import weather_factor


class TestNameNormalization(unittest.TestCase):
    def test_accents_and_suffixes(self):
        # "Durán" vs "Duran" and "García Jr." vs "Garcia" failed exact-match lookups before
        self.assertEqual(norm_name("Ezequiel Durán"), norm_name("Ezequiel Duran"))
        self.assertEqual(norm_name("Luis García Jr."), norm_name("Luis Garcia"))
        self.assertEqual(norm_name("Jazz Chisholm Jr."), "jazz chisholm")


class TestScoring(unittest.TestCase):
    def test_verdict_bands(self):
        self.assertEqual(scoring.verdict(4), "Strong Play")
        self.assertEqual(scoring.verdict(1), "Consider")
        self.assertEqual(scoring.verdict(0), "Pass")

    def test_score_sums_any_number_of_factors(self):
        # sport-agnostic: MLB passes 5 factors, a sport with fewer/more still works
        total, v = scoring.score("Elite", 1, -1)
        self.assertEqual((total, v), (2, "Consider"))
        total2, v2 = scoring.score("Elite", 1, 1, -1, 0, 0)
        self.assertEqual((total2, v2), (3, "Consider"))


class TestPoisson(unittest.TestCase):
    def test_thresholds(self):
        self.assertEqual(best_threshold(1.0)[0], 1)          # ~63% for 1+
        self.assertEqual(best_threshold(2.17)[0], 2)         # 2+ at ~64%
        self.assertIsNone(best_threshold(0.5))               # 39% -- nothing clears 55%

    def test_edge_math(self):
        e = edge(2.17, 1.5, 0.51)
        self.assertGreater(e["edge_pts"], 10)
        self.assertAlmostEqual(model_over_prob(1.0, 0.5), poisson_p_at_least(1.0, 1))


class TestNormalModel(unittest.TestCase):
    def test_p_over_symmetric_at_mean(self):
        self.assertAlmostEqual(normal_model.p_over(250, 40, 250), 0.5, places=3)

    def test_p_over_monotonic(self):
        self.assertGreater(normal_model.p_over(250, 40, 200), normal_model.p_over(250, 40, 300))

    def test_best_threshold_continuous_clears_min_conf(self):
        bt = normal_model.best_threshold_continuous(250, 40, min_conf=0.55)
        self.assertIsNotNone(bt)
        x, p = bt
        self.assertGreaterEqual(p, 0.55)
        self.assertLess(x, 250)  # threshold below the mean to clear >50% confidence

    def test_zero_spread_is_safe(self):
        self.assertIsNone(normal_model.best_threshold_continuous(250, 0))


class TestOddsMath(unittest.TestCase):
    def test_vig_removal(self):
        self.assertAlmostEqual(odds_math.fair_over_prob(-110, -110), 0.5)

    def test_consensus_line(self):
        quotes = [{"book": "a", "line": 1.5, "over_price": -120, "under_price": 100},
                  {"book": "b", "line": 1.5, "over_price": -115, "under_price": -105}]
        c = odds_math.consensus_line(quotes)
        self.assertEqual(c["line"], 1.5)
        self.assertTrue(0.5 < c["fair_over_prob"] < 0.6)

    def test_consensus_yesno_has_no_line_step(self):
        # e.g. NFL's player_anytime_td market -- Yes/No, no point/line at all
        quotes = [{"book": "a", "yes_price": 150, "no_price": -180},
                  {"book": "b", "yes_price": 140, "no_price": -170}]
        c = odds_math.consensus_yesno(quotes)
        self.assertIn("fair_yes_prob", c)
        self.assertEqual(c["books"], 2)

    def test_fair_probs_2way_matches_fair_over_prob(self):
        # fair_probs is the N-way generalization of fair_over_prob -- the N=2 case must be
        # numerically identical (regression-proves the generalization is correct), not just
        # "close enough" -- built for soccer's 3-way match result / N-way correct score.
        self.assertAlmostEqual(odds_math.fair_probs([-110, -110])[0], odds_math.fair_over_prob(-110, -110))

    def test_fair_probs_3way_sums_to_one(self):
        probs = odds_math.fair_probs([150, 220, 260])  # a real 3-way home/draw/away price set
        self.assertAlmostEqual(sum(probs), 1.0)
        self.assertEqual(len(probs), 3)

    def test_fair_probs_missing_price_returns_none(self):
        # a partial outcome set can't be fairly normalized -- see fair_probs's own docstring
        self.assertIsNone(odds_math.fair_probs([150, None, 260]))

    def test_consensus_multiway_averages_across_books(self):
        quotes = [{"book": "a", "home": 150, "away": 260, "draw": 220},
                  {"book": "b", "home": 145, "away": 250, "draw": 230}]
        c = odds_math.consensus_multiway(quotes, ["home", "away", "draw"])
        self.assertEqual(c["books"], 2)
        self.assertAlmostEqual(sum(c["fair_probs"].values()), 1.0, places=2)

    def test_consensus_multiway_skips_book_missing_an_outcome(self):
        quotes = [{"book": "a", "home": 150, "away": 260, "draw": 220},
                  {"book": "b", "home": 145, "away": 250}]  # no draw price -- must be skipped
        c = odds_math.consensus_multiway(quotes, ["home", "away", "draw"])
        self.assertEqual(c["books"], 1)


class TestTeamRating(unittest.TestCase):
    def test_pythagorean_outscoring_2to1(self):
        # a team that outscores opponents 2:1 should show a decisively high win%
        self.assertAlmostEqual(pythagorean_win_pct(200, 100, 2.0), 0.8)

    def test_pythagorean_no_games_played_is_neutral(self):
        # 0-0 (hasn't played yet this season) must not divide by zero or look "elite" --
        # real bug found live during the moneyline build: a 0-0 team defaulting to anything
        # other than neutral gets compared against a real opponent's real record as if it
        # were meaningful signal.
        self.assertEqual(pythagorean_win_pct(0, 0, 1.83), 0.5)

    def test_log5_equal_teams_is_a_coin_flip(self):
        self.assertAlmostEqual(log5(0.5, 0.5), 0.5)

    def test_log5_complementary(self):
        # P(A beats B) + P(B beats A) must sum to 1 -- same two teams, either direction
        p_a, p_b = 0.65, 0.40
        self.assertAlmostEqual(log5(p_a, p_b) + log5(p_b, p_a), 1.0)

    def test_log5_favors_the_stronger_team(self):
        self.assertGreater(log5(0.7, 0.3), 0.5)


class TestWeather(unittest.TestCase):
    def test_roofed_venue_always_neutral(self):
        venue = {"name": "Dome Stadium", "lat": 0, "lon": 0, "roof": "dome"}
        f, note = weather_factor(venue, {"temp_f": 100, "wind_mph": 30})
        self.assertEqual(f, 0)
        self.assertIn("neutral", note)

    def test_missing_cf_bearing_skips_wind_direction_bonus(self):
        # a sport with no bearing table (e.g. NFL v1) shouldn't crash, just skip that bonus
        venue = {"name": "Open Field", "lat": 0, "lon": 0, "roof": "open"}
        f, note = weather_factor(venue, {"temp_f": 70, "wind_mph": 20, "wind_dir_deg": 90})
        self.assertEqual(f, 0)
        self.assertNotIn("OUT", note)
        self.assertNotIn("IN", note)

    def test_hot_scores_plus_one(self):
        venue = {"name": "Open Field", "lat": 0, "lon": 0, "roof": "open"}
        f, _ = weather_factor(venue, {"temp_f": 90})
        self.assertEqual(f, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
