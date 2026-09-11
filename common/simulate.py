"""Monte Carlo simulation layer -- runs repeated trials over the SAME probability models
already in common/poisson.py and sports/soccer/core.py's goal-expectancy grid, rather than
a separate predictive model. A trial count (default 10,000) converges to the same
probability the closed-form math already returns directly (see
tests/common/test_simulate.py's consistency check) -- this module exists for two things the
closed-form math alone doesn't give you:

  1. A genuine "N of 10,000 trials" hit count to display instead of a bare percentage --
     same number, different (often more trusted-looking) framing.
  2. Simulating multiple correlated markets (e.g. match result AND both-teams-to-score AND
     a scoreline) from the SAME trial batch instead of resolving each one from an isolated
     closed-form call, so every number quoted for one match comes from one consistent set
     of hypothetical outcomes.

Pure stdlib (random + math) -- no numpy/scipy, the same constraint sports/soccer/core.py's
own docstring states for the Poisson math it's built on.
"""
from __future__ import annotations

import math
import random

DEFAULT_TRIALS = 10_000


def _poisson_variate(rng: random.Random, lam: float) -> int:
    """One Poisson(lam) draw via Knuth's algorithm (product of uniforms until it drops
    below exp(-lam)). Fine for the small lambdas (typically well under 5) any sport in this
    project ever produces for a single team/player rate; not the fastest method for large
    lambda, but none of this project's models ever need one."""
    if lam <= 0:
        return 0
    limit = math.exp(-lam)
    k, p = 0, 1.0
    while True:
        k += 1
        p *= rng.random()
        if p <= limit:
            return k - 1


def simulate_poisson_over(lam: float, line: float, trials: int = DEFAULT_TRIALS,
                           seed: int | None = None) -> dict:
    """Monte Carlo restatement of common.poisson.model_over_prob -- same P(X > line), just
    counted across real sampled trials instead of summed from the CDF directly."""
    rng = random.Random(seed)
    threshold = math.floor(line) + 1
    hits = sum(1 for _ in range(trials) if _poisson_variate(rng, lam) >= threshold)
    return {"trials": trials, "hits": hits, "hit_rate": hits / trials}


def simulate_normal_over(mean: float, sd: float, line: float, trials: int = DEFAULT_TRIALS,
                          seed: int | None = None) -> dict:
    """Continuous-stat sibling of simulate_poisson_over -- Monte Carlo restatement of
    common.normal_model.p_over, for yardage-shaped props."""
    rng = random.Random(seed)
    if sd <= 0:
        hits = trials if mean > line else 0
    else:
        hits = sum(1 for _ in range(trials) if rng.gauss(mean, sd) > line)
    return {"trials": trials, "hits": hits, "hit_rate": hits / trials}


def simulate_match_poisson(home_exp: float, away_exp: float, trials: int = DEFAULT_TRIALS,
                            seed: int | None = None) -> dict:
    """Runs `trials` independent (home_goals, away_goals) draws from the SAME independent-
    Poisson model sports/soccer/core.py's goal_grid computes in closed form, in one batch --
    match_result/btts/correct_score can then all be read off the same trial set (see module
    docstring) instead of being resimulated separately per market.

    -> {"trials", "home_wins", "draws", "away_wins", "btts_yes", "scorelines": {(h, a): count}}
    """
    rng = random.Random(seed)
    home_wins = draws = away_wins = btts_yes = 0
    scorelines: dict[tuple[int, int], int] = {}
    for _ in range(trials):
        h = _poisson_variate(rng, home_exp)
        a = _poisson_variate(rng, away_exp)
        if h > a:
            home_wins += 1
        elif h < a:
            away_wins += 1
        else:
            draws += 1
        if h >= 1 and a >= 1:
            btts_yes += 1
        key = (h, a)
        scorelines[key] = scorelines.get(key, 0) + 1
    return {"trials": trials, "home_wins": home_wins, "draws": draws, "away_wins": away_wins,
            "btts_yes": btts_yes, "scorelines": scorelines}
