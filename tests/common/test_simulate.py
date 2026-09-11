"""Tests for common/simulate.py (Monte Carlo layer) and common/narrative.py (templater).

Consistency checks matter more than exact values here: a Monte Carlo hit_rate is a random
variable, not the closed-form number -- these tests confirm it CONVERGES to the closed-form
answer within sampling error at a fixed seed, not that it equals it exactly.
"""
import math
import unittest

from common.narrative import simulation_narrative
from common.normal_model import p_over
from common.poisson import model_over_prob
from common.simulate import simulate_match_poisson, simulate_normal_over, simulate_poisson_over


class TestSimulatePoissonOver(unittest.TestCase):
    def test_converges_to_closed_form(self):
        lam, line = 2.17, 1.5
        closed_form = model_over_prob(lam, line)
        sim = simulate_poisson_over(lam, line, trials=20_000, seed=42)
        self.assertAlmostEqual(sim["hit_rate"], closed_form, delta=0.02)
        self.assertEqual(sim["trials"], 20_000)
        self.assertEqual(sim["hits"], round(sim["hit_rate"] * sim["trials"]))

    def test_deterministic_with_seed(self):
        a = simulate_poisson_over(1.3, 0.5, trials=5_000, seed=7)
        b = simulate_poisson_over(1.3, 0.5, trials=5_000, seed=7)
        self.assertEqual(a, b)

    def test_zero_lambda_never_hits(self):
        sim = simulate_poisson_over(0.0, 0.5, trials=1_000, seed=1)
        self.assertEqual(sim["hits"], 0)


class TestSimulateNormalOver(unittest.TestCase):
    def test_converges_to_closed_form(self):
        mean, sd, line = 250, 40, 260
        closed_form = p_over(mean, sd, line)
        sim = simulate_normal_over(mean, sd, line, trials=20_000, seed=42)
        self.assertAlmostEqual(sim["hit_rate"], closed_form, delta=0.02)

    def test_zero_sd_is_safe_and_deterministic(self):
        self.assertEqual(simulate_normal_over(250, 0, 200, trials=100)["hit_rate"], 1.0)
        self.assertEqual(simulate_normal_over(250, 0, 300, trials=100)["hit_rate"], 0.0)


class TestSimulateMatchPoisson(unittest.TestCase):
    def test_outcome_counts_sum_to_trials(self):
        sim = simulate_match_poisson(1.6, 1.1, trials=5_000, seed=3)
        self.assertEqual(sim["home_wins"] + sim["draws"] + sim["away_wins"], 5_000)

    def test_converges_to_closed_form_match_result(self):
        # sports/soccer/core.py's own closed-form match_result_probs, reused here rather
        # than reimplemented -- this is the consistency check the module docstring promises.
        from sports.soccer.core import match_result_probs
        home_exp, away_exp = 1.6, 1.1
        p_home, p_draw, p_away = match_result_probs(home_exp, away_exp)
        sim = simulate_match_poisson(home_exp, away_exp, trials=30_000, seed=42)
        self.assertAlmostEqual(sim["home_wins"] / sim["trials"], p_home, delta=0.02)
        self.assertAlmostEqual(sim["draws"] / sim["trials"], p_draw, delta=0.02)
        self.assertAlmostEqual(sim["away_wins"] / sim["trials"], p_away, delta=0.02)

    def test_converges_to_closed_form_btts(self):
        from sports.soccer.core import btts_prob
        home_exp, away_exp = 1.6, 1.1
        sim = simulate_match_poisson(home_exp, away_exp, trials=30_000, seed=42)
        self.assertAlmostEqual(sim["btts_yes"] / sim["trials"], btts_prob(home_exp, away_exp), delta=0.02)

    def test_scorelines_sum_to_trials(self):
        sim = simulate_match_poisson(1.3, 0.9, trials=2_000, seed=9)
        self.assertEqual(sum(sim["scorelines"].values()), 2_000)


class TestSimulationNarrative(unittest.TestCase):
    def test_basic_sentence_shape(self):
        text = simulation_narrative("Under 3.5 Goals", 0.86, 10_000, book_prob=0.68, edge_pts=18.0)
        self.assertIn("10,000 simulations", text)
        self.assertIn("86%", text)
        self.assertIn("18 points clear of the 68%", text)

    def test_negative_edge_reads_below(self):
        text = simulation_narrative("Over 2.5 Goals", 0.40, 10_000, book_prob=0.55, edge_pts=-15.0)
        self.assertIn("below the 55%", text)

    def test_omits_book_comparison_when_missing(self):
        text = simulation_narrative("Draw", 0.30, 10_000)
        self.assertNotIn("clear of", text)
        self.assertNotIn("below", text)

    def test_includes_recent_form_when_given(self):
        text = simulation_narrative("Draw", 0.30, 10_000, recent_form=(6, 8))
        self.assertIn("6 of the last 8 comparable matches landed the same side (75%)", text)

    def test_omits_recent_form_when_not_given(self):
        text = simulation_narrative("Draw", 0.30, 10_000)
        self.assertNotIn("comparable matches", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
