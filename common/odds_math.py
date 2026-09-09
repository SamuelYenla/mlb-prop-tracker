"""Vig-removal and consensus math for posted prop lines -- pure math, no sport, no network.

Shared by every sport's odds.py wrapper. Over/Under markets (a numeric line) use
consensus_line; Yes/No markets (e.g. NFL's anytime-TD scorer, which has a price but no
line) use consensus_yesno. The vig-removal formula itself (fair_over_prob) is identical
either way -- Yes/No is just Over/Under with no line attached.

fair_probs() generalizes the same "normalize implied probabilities by their sum" logic to
any number of mutually-exclusive outcomes -- added for soccer's 3-way match result
(Home/Draw/Away) and N-way correct-score markets, neither of which fit the strictly-2-way
fair_over_prob. fair_over_prob(a, b) and fair_probs([a, b])[0] are mathematically identical
(the N=2 case of the same normalization) -- tested as a regression check, not just asserted.
"""
from __future__ import annotations


def american_to_implied(price: float | int | None) -> float | None:
    if price is None:
        return None
    price = float(price)
    if price < 0:
        return -price / (-price + 100.0)
    return 100.0 / (price + 100.0)


def fair_over_prob(over_price, under_price) -> float | None:
    """Remove the vig by normalizing both sides; returns fair P(over) (or P(yes))."""
    po, pu = american_to_implied(over_price), american_to_implied(under_price)
    if po is None and pu is None:
        return None
    if po is None:
        return 1 - pu
    if pu is None:
        return po
    return po / (po + pu)


def consensus_line(quotes: list[dict]) -> dict | None:
    """Median line across books + mean fair over-prob at that line."""
    if not quotes:
        return None
    lines = sorted(q["line"] for q in quotes if q.get("line") is not None)
    if not lines:
        return None
    med = lines[len(lines) // 2]
    at_line = [q for q in quotes if q.get("line") == med]
    probs = [p for p in (fair_over_prob(q.get("over_price"), q.get("under_price")) for q in at_line) if p]
    return {"line": med, "fair_over_prob": sum(probs) / len(probs) if probs else None,
            "books": len(at_line)}


def consensus_yesno(quotes: list[dict]) -> dict | None:
    """Mean fair yes-probability across books for a line-less Yes/No market.

    quotes: [{"book":..., "yes_price":..., "no_price":...}, ...]
    """
    if not quotes:
        return None
    probs = [p for p in (fair_over_prob(q.get("yes_price"), q.get("no_price")) for q in quotes) if p is not None]
    if not probs:
        return None
    return {"fair_yes_prob": sum(probs) / len(probs), "books": len(quotes)}


def fair_probs(prices: list) -> list[float] | None:
    """Remove the vig from N mutually-exclusive, exhaustive outcomes (e.g. soccer's 3-way
    Home/Draw/Away, or one book's full set of priced correct-score outcomes) by normalizing
    their implied probabilities to sum to 1. Returns None if any price is missing -- a
    partial outcome set can't be fairly normalized (unlike a market where one side going
    missing still leaves a usable implied probability from the other, per fair_over_prob's
    own None-handling, this function requires all N prices)."""
    implied = [american_to_implied(p) for p in prices]
    if not implied or any(p is None for p in implied):
        return None
    total = sum(implied)
    if total <= 0:
        return None
    return [p / total for p in implied]


def consensus_multiway(quotes: list[dict], outcome_keys: list[str]) -> dict | None:
    """Mean fair probability per outcome across books for an N-way mutually-exclusive
    market (soccer match result, correct score).

    quotes: [{"book":..., <outcome_key>: price, ...}, ...] -- one row per book, each row
    carrying a price for every outcome in outcome_keys (a book missing any one outcome is
    skipped entirely, same reasoning as fair_probs -- don't normalize a partial set).
    -> {"fair_probs": {outcome_key: prob, ...}, "books": N}
    """
    per_outcome: dict[str, list[float]] = {k: [] for k in outcome_keys}
    books_used = 0
    for q in quotes:
        probs = fair_probs([q.get(k) for k in outcome_keys])
        if probs is None:
            continue
        books_used += 1
        for k, p in zip(outcome_keys, probs):
            per_outcome[k].append(p)
    if not books_used:
        return None
    return {"fair_probs": {k: sum(v) / len(v) for k, v in per_outcome.items() if v},
            "books": books_used}
