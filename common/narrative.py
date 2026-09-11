"""Plain-English sentence templater for a simulated pick -- turns numbers that already exist
elsewhere in this codebase (hit_rate from common.simulate, edge_pts from
common.poisson.edge/common.normal_model.edge_normal, book-implied probability from
common.odds_math) into one readable sentence, so the web UI can show prose without an LLM
call on every card. This module only formats; it computes nothing new and fabricates
nothing -- a field it doesn't have (book price, recent-form history) is simply left out of
the sentence rather than guessed.
"""
from __future__ import annotations


def simulation_narrative(side: str, hit_rate: float, trials: int, book_prob: float | None = None,
                          edge_pts: float | None = None, recent_form: tuple[int, int] | None = None) -> str:
    """-> a sentence like:
    "Across 10,000 simulations, Under 3.5 Goals hit 86% of the time -- 18 points clear of
    the 68% the book implies. 7 of the last 8 comparable matches landed the same side (88%)."

    `side` is the plain-English pick, e.g. "Under 3.5 Goals" or "Sevilla to keep a clean
    sheet". `recent_form` is (hits, sample) over the last `sample` comparable matches --
    omitted (not shown as a fabricated 0/0) when the caller has no such history to pass; most
    sports in this project don't pull a per-market recent-form backtest yet, a real,
    documented gap tracked at the call site, not hidden here.
    """
    pct = round(hit_rate * 100)
    sentence = f"Across {trials:,} simulations, {side} hit {pct}% of the time"
    if book_prob is not None and edge_pts is not None:
        book_pct = round(book_prob * 100)
        direction = "clear of" if edge_pts >= 0 else "below"
        sentence += f" -- {abs(round(edge_pts))} points {direction} the {book_pct}% the book implies"
    sentence += "."
    if recent_form is not None:
        hits, sample = recent_form
        if sample > 0:
            form_pct = round(hits / sample * 100)
            sentence += f" {hits} of the last {sample} comparable matches landed the same side ({form_pct}%)."
    return sentence
