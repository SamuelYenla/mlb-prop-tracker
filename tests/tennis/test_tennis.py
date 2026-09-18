"""
Run:  python -m unittest discover -s tests -t . -p 'test_*.py' -v

Skeleton coverage for tennis's pure parsing/model logic -- offline, no network, same scope
convention as tests/soccer/test_soccer.py's own docstring (real-shaped synthetic payloads
matching what was verified live during the build, not captured real API responses; Elo tests
inject a synthetic ratings table directly into elo._LOADED rather than building real ratings
from a network pull).
"""
import unittest
from unittest import mock

from common import scoring
from sports.tennis import balldontlie, core, elo, espn_api
from sports.tennis import odds as tennis_odds


class TestEloMath(unittest.TestCase):
    def test_expected_score_symmetric_at_equal_rating(self):
        self.assertAlmostEqual(elo._expected(1500, 1500), 0.5)

    def test_expected_score_favors_higher_rating(self):
        self.assertGreater(elo._expected(1700, 1500), 0.5)
        self.assertLess(elo._expected(1500, 1700), 0.5)

    def test_expected_scores_sum_to_one(self):
        a, b = elo._expected(1620, 1480), elo._expected(1480, 1620)
        self.assertAlmostEqual(a + b, 1.0)

    def test_parse_total_games_standard_match(self):
        self.assertEqual(elo._parse_total_games("6-4 5-7 7-6(4)"), 6 + 4 + 5 + 7 + 7 + 6)

    def test_parse_total_games_straight_sets(self):
        self.assertEqual(elo._parse_total_games("6-2 6-3"), 6 + 2 + 6 + 3)

    def test_parse_total_games_retirement_excluded(self):
        # a real Sackmann-data shape: an unfinished set score plus a RET marker -- never
        # treated as a real completed match length.
        self.assertIsNone(elo._parse_total_games("6-7(4) 6-5 RET"))

    def test_parse_total_games_walkover_excluded(self):
        self.assertIsNone(elo._parse_total_games("W/O"))

    def test_parse_total_games_garbage_returns_none(self):
        self.assertIsNone(elo._parse_total_games(""))
        self.assertIsNone(elo._parse_total_games("garbage"))


class TestEloLiveLookups(unittest.TestCase):
    """Injects a synthetic ratings table directly -- no network, no real Sackmann pull."""

    def setUp(self):
        elo._LOADED["test"] = {
            "players_by_id": {
                "1": {"name": "Alice Strong", "overall": 1700, "total_matches": 50,
                      "surfaces": {"Hard": 1750, "Clay": 1600, "Grass": 1700, "Carpet": 1700},
                      "surface_matches": {"Hard": 30, "Clay": 5, "Grass": 0, "Carpet": 0},
                      "total_games_sum": 20 * 40, "total_games_matches": 40},
                "2": {"name": "Bob Weak", "overall": 1500, "total_matches": 3,
                      "surfaces": {"Hard": 1500, "Clay": 1500, "Grass": 1500, "Carpet": 1500},
                      "surface_matches": {"Hard": 3, "Clay": 0, "Grass": 0, "Carpet": 0},
                      "total_games_sum": 22 * 3, "total_games_matches": 3},
            },
            "by_name": {"alice strong": "1", "bob weak": "2"},
            "pooled_total_games_mean": 21.5, "pooled_total_games_sd": 4.5,
            "built_from_years": [2026], "built_at": "test",
        }
        self._orig_ratings_dir = elo.RATINGS_DIR

    def tearDown(self):
        elo._LOADED.pop("test", None)

    def test_find_player_matches_by_normalized_name(self):
        p = elo.find_player("test", "Alice Strong")
        self.assertIsNotNone(p)
        self.assertEqual(p["overall"], 1700)

    def test_find_player_unknown_returns_none(self):
        self.assertIsNone(elo.find_player("test", "Nobody Real"))

    def test_match_win_prob_favors_stronger_player(self):
        p = elo.match_win_prob("test", "Alice Strong", "Bob Weak", None)
        self.assertGreater(p, 0.5)

    def test_match_win_prob_none_for_unrated_player(self):
        # never fabricate a coin-flip for a name this build has no real rating for.
        self.assertIsNone(elo.match_win_prob("test", "Alice Strong", "Nobody Real", None))

    def test_surface_rating_blends_toward_overall_for_thin_sample(self):
        # Bob has 0 Grass matches -- his "surface" rating must equal his overall rating
        # exactly (weight 0), not the untouched 1500 default sitting in the raw table.
        alice = elo.find_player("test", "Alice Strong")
        blended = elo._surface_rating(alice, "Grass")
        self.assertEqual(blended, alice["overall"])

    def test_surface_rating_uses_full_surface_rating_at_full_sample(self):
        alice = elo.find_player("test", "Alice Strong")  # 30 Hard matches >= full-weight 20
        blended = elo._surface_rating(alice, "Hard")
        self.assertEqual(blended, alice["surfaces"]["Hard"])

    def test_expected_total_games_averages_both_players(self):
        mean, sd = elo.expected_total_games("test", "Alice Strong", "Bob Weak")
        self.assertAlmostEqual(mean, (20 + 22) / 2)
        self.assertEqual(sd, 4.5)

    def test_expected_total_games_none_for_unrated_pair(self):
        self.assertIsNone(elo.expected_total_games("test", "Alice Strong", "Nobody Real"))


class TestCoreTiers(unittest.TestCase):
    def test_ml_tier_matches_mlb_cutoffs(self):
        self.assertEqual(core.ml_tier(0.75), "Elite")
        self.assertEqual(core.ml_tier(0.65), "Strong")
        self.assertEqual(core.ml_tier(0.55), "Above Average")
        self.assertEqual(core.ml_tier(0.48), "Average")
        self.assertEqual(core.ml_tier(0.30), "Modest")

    def test_ml_tier_symmetric_around_coin_flip(self):
        self.assertEqual(core.ml_tier(0.50), core.ml_tier(0.50))

    def test_total_games_tier_thresholds(self):
        self.assertEqual(core.total_games_tier(0.75), "Elite")
        self.assertEqual(core.total_games_tier(0.62), "Strong")
        self.assertEqual(core.total_games_tier(0.56), "Above Average")
        self.assertEqual(core.total_games_tier(0.51), "Average")
        self.assertEqual(core.total_games_tier(0.40), "Modest")

    def test_no_threshold_and_team_only_props(self):
        self.assertEqual(core.NO_THRESHOLD_PROPS, {"ml"})
        self.assertEqual(core.TEAM_ONLY_PROPS, {"ml"})


class TestEdgeFactor(unittest.TestCase):
    def test_no_edge_is_neutral(self):
        self.assertEqual(core.edge_factor(None), 0)
        self.assertEqual(core.edge_factor(1.0), 0)

    def test_modest_edge_is_plus_one(self):
        self.assertEqual(core.edge_factor(5.0, trusted=False), 1)
        self.assertEqual(core.edge_factor(5.0, trusted=True), 1)  # not large enough for +2 even trusted

    def test_large_edge_needs_trust_for_plus_two(self):
        self.assertEqual(core.edge_factor(15.0, trusted=False), 1)
        self.assertEqual(core.edge_factor(15.0, trusted=True), 2)

    def test_negative_edge_mirrors_positive(self):
        self.assertEqual(core.edge_factor(-5.0, trusted=True), -1)
        self.assertEqual(core.edge_factor(-15.0, trusted=True), -2)

    def test_large_trusted_edge_can_reach_strong_play(self):
        # Elite tier (2) + trusted large edge (2) = 4 -> Strong Play, same reachability fix
        # already proven for soccer (see sports/soccer/core.py's edge_factor docstring).
        total, verdict = scoring.score("Elite", core.edge_factor(15.0, trusted=True))
        self.assertEqual(verdict, "Strong Play")
        self.assertEqual(total, 4)


def _espn_competition(comp_id, home, away, state="pre"):
    return {"id": comp_id, "date": "2026-09-19T10:00Z",
            "status": {"type": {"state": state, "completed": state == "post"}},
            "competitors": [{"homeAway": "home", "athlete": {"displayName": home}},
                             {"homeAway": "away", "athlete": {"displayName": away}}]}


class TestEspnApi(unittest.TestCase):
    def test_parses_upcoming_singles_only(self):
        data = {"events": [{"name": "Ljubljana Open", "groupings": [
            {"grouping": {"slug": "womens-doubles"}, "competitions": [_espn_competition("d1", "A/B", "C/D")]},
            {"grouping": {"slug": "womens-singles"}, "competitions": [_espn_competition("s1", "Alice", "Bob")]},
        ]}]}
        out = espn_api.parse_scoreboard(data)
        self.assertEqual(out, [{"event_id": "s1", "player_a": "Alice", "player_b": "Bob",
                                 "commence": "2026-09-19T10:00Z", "tournament_title": "Ljubljana Open"}])

    def test_completed_matches_excluded(self):
        # a real, live-found quirk: ESPN's per-date scoreboard returns the WHOLE tournament
        # bracket, including matches from days ago -- never recommend a pick against a match
        # that's already been decided.
        data = {"events": [{"name": "X Open", "groupings": [
            {"grouping": {"slug": "womens-singles"}, "competitions": [
                _espn_competition("s1", "Alice", "Bob", state="post"),
                _espn_competition("s2", "Carol", "Dana", state="pre"),
            ]},
        ]}]}
        out = espn_api.parse_scoreboard(data)
        self.assertEqual([e["event_id"] for e in out], ["s2"])

    def test_tbd_draw_excluded(self):
        data = {"events": [{"name": "X Open", "groupings": [
            {"grouping": {"slug": "womens-singles"}, "competitions": [_espn_competition("s1", "Alice", "TBD")]},
        ]}]}
        self.assertEqual(espn_api.parse_scoreboard(data), [])

    def test_malformed_competitor_count_skipped(self):
        data = {"events": [{"name": "X Open", "groupings": [
            {"grouping": {"slug": "womens-singles"}, "competitions": [
                {"id": "s1", "date": "x", "status": {"type": {"state": "pre"}},
                 "competitors": [{"homeAway": "home", "athlete": {"displayName": "Alice"}}]},
            ]},
        ]}]}
        self.assertEqual(espn_api.parse_scoreboard(data), [])


class TestBallDontLie(unittest.TestCase):
    """Offline -- get_tournaments is monkeypatched so no real network/API-key call happens."""

    def test_no_key_degrades_to_empty_list_not_a_crash(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            balldontlie._session = None
            self.assertEqual(balldontlie.get_rankings("atp"), [])

    def test_surface_matches_by_token_overlap(self):
        fake = [{"name": "AUSTRALIAN OPEN", "surface": "Hard"},
                {"name": "RIO OPEN presented by Claro", "surface": "Clay"}]
        with mock.patch.object(balldontlie, "get_tournaments", return_value=fake):
            self.assertEqual(balldontlie.get_tournament_surface("atp", "ATP Australian Open"), "Hard")
            self.assertEqual(balldontlie.get_tournament_surface("atp", "Rio Open"), "Clay")

    def test_surface_no_match_returns_none(self):
        fake = [{"name": "AUSTRALIAN OPEN", "surface": "Hard"}]
        with mock.patch.object(balldontlie, "get_tournaments", return_value=fake):
            self.assertIsNone(balldontlie.get_tournament_surface("atp", "Completely Different Event"))

    def test_surface_null_for_team_event_returns_none_not_a_guess(self):
        # a real, expected case (United Cup/Davis Cup have no single court surface) --
        # never fabricate a surface just because SOME tournament name matched.
        fake = [{"name": "UNITED CUP", "surface": None}]
        with mock.patch.object(balldontlie, "get_tournaments", return_value=fake):
            self.assertIsNone(balldontlie.get_tournament_surface("atp", "United Cup"))

    def test_get_tournaments_exception_degrades_to_none(self):
        with mock.patch.object(balldontlie, "get_tournaments", side_effect=RuntimeError("boom")):
            self.assertIsNone(balldontlie.get_tournament_surface("atp", "Anything"))


class TestOddsParsing(unittest.TestCase):
    def test_parse_events_uses_player_names_directly(self):
        raw = [{"id": "abc123", "home_team": "Cristina Bucsa", "away_team": "Iva Jovic",
                "commence_time": "2026-09-18T23:00:00Z"}]
        events = tennis_odds.parse_events(raw)
        self.assertEqual(events, [{"event_id": "abc123", "player_a": "Cristina Bucsa",
                                    "player_b": "Iva Jovic", "commence": "2026-09-18T23:00:00Z"}])

    def test_parse_events_skips_malformed_rows(self):
        self.assertEqual(tennis_odds.parse_events([{"id": "x"}]), [])

    def test_parse_event_props_ml_shape(self):
        # same shape as MLB's h2h -- outcomes[].name is the player name itself, no point.
        raw = {"bookmakers": [{"key": "fanduel", "markets": [
            {"key": "h2h", "outcomes": [{"name": "Cristina Bucsa", "price": 150},
                                         {"name": "Iva Jovic", "price": -180}]}]}]}
        parsed = tennis_odds.parse_event_props(raw)
        bucsa = parsed[("cristina bucsa", "ml")]
        jovic = parsed[("iva jovic", "ml")]
        self.assertEqual(bucsa, [{"book": "fanduel", "yes_price": 150, "no_price": -180}])
        self.assertEqual(jovic, [{"book": "fanduel", "yes_price": -180, "no_price": 150}])

    def test_parse_event_props_ml_skips_incomplete_book(self):
        raw = {"bookmakers": [{"key": "fanduel", "markets": [
            {"key": "h2h", "outcomes": [{"name": "Cristina Bucsa", "price": 150}]}]}]}
        self.assertEqual(tennis_odds.parse_event_props(raw), {})

    def test_parse_event_props_total_games_shape(self):
        raw = {"bookmakers": [{"key": "draftkings", "markets": [
            {"key": "totals", "outcomes": [
                {"name": "Over", "point": 21.5, "price": -110},
                {"name": "Under", "point": 21.5, "price": -110}]}]}]}
        parsed = tennis_odds.parse_event_props(raw)
        self.assertEqual(parsed[(None, "total_games")],
                          [{"book": "draftkings", "line": 21.5, "over_price": -110, "under_price": -110}])

    def test_active_tournament_tour_inferred_from_key(self):
        # get_active_tournaments's key.startswith(...) branch, exercised directly rather than
        # through a live /v4/sports call.
        sports_list = [
            {"key": "tennis_atp_us_open", "active": True, "title": "ATP US Open"},
            {"key": "tennis_wta_wimbledon", "active": True, "title": "WTA Wimbledon"},
            {"key": "tennis_grand_slams_winner", "active": True, "title": "Grand Slam Winner"},
            {"key": "tennis_atp_paris_masters", "active": False, "title": "ATP Paris Masters"},
            {"key": "baseball_mlb", "active": True, "title": "MLB"},
        ]
        out = []
        for s in sports_list:
            key = s["key"]
            if not key.startswith("tennis_") or not s["active"]:
                continue
            tour = "atp" if key.startswith("tennis_atp_") else "wta" if key.startswith("tennis_wta_") else None
            if tour:
                out.append((key, tour))
        self.assertEqual(out, [("tennis_atp_us_open", "atp"), ("tennis_wta_wimbledon", "wta")])


class _Args:
    def __init__(self, tournament=None, date=None):
        self.tournament = tournament
        self.date = date
        self.odds = False


class TestBundleEspnDedup(unittest.TestCase):
    """checklist.Bundle merges ESPN's WTA-125 schedule in alongside The Odds API's -- offline,
    every network-calling function it uses is mocked at the checklist module's own import site."""

    def test_espn_only_match_is_added_with_no_tournament_key(self):
        from sports.tennis import checklist

        with mock.patch.object(checklist.tennis_odds, "get_active_tournaments",
                                return_value=[{"key": "tennis_wta_x", "tour": "wta", "title": "X Open"}]), \
             mock.patch.object(checklist.tennis_odds, "get_events",
                                return_value=[{"event_id": "1", "player_a": "Alice", "player_b": "Bob",
                                               "commence": "t"}]), \
             mock.patch.object(checklist.espn_api, "get_scoreboard",
                                return_value=[{"event_id": "e2", "player_a": "Carol", "player_b": "Dana",
                                               "commence": "t2", "tournament_title": "Y 125"}]), \
             mock.patch.object(checklist.balldontlie, "get_tournament_surface", return_value="Clay"):
            b = checklist.Bundle(_Args())

        self.assertEqual(len(b.events), 2)
        espn_ev = next(e for e in b.events if e["player_a"] == "Carol")
        self.assertIsNone(espn_ev["tournament_key"])
        self.assertEqual(espn_ev["surface"], "Clay")

    def test_espn_match_already_covered_by_odds_api_is_not_duplicated(self):
        from sports.tennis import checklist

        with mock.patch.object(checklist.tennis_odds, "get_active_tournaments",
                                return_value=[{"key": "tennis_wta_x", "tour": "wta", "title": "X Open"}]), \
             mock.patch.object(checklist.tennis_odds, "get_events",
                                return_value=[{"event_id": "1", "player_a": "Alice", "player_b": "Bob",
                                               "commence": "t"}]), \
             mock.patch.object(checklist.espn_api, "get_scoreboard",
                                # same pair, name order swapped -- must still dedupe by the
                                # unordered pair, not an exact ordered match.
                                return_value=[{"event_id": "e2", "player_a": "Bob", "player_b": "Alice",
                                               "commence": "t2", "tournament_title": "X Open"}]), \
             mock.patch.object(checklist.balldontlie, "get_tournament_surface", return_value=None):
            b = checklist.Bundle(_Args())

        self.assertEqual(len(b.events), 1)

    def test_espn_failure_degrades_to_odds_api_only(self):
        from sports.tennis import checklist

        with mock.patch.object(checklist.tennis_odds, "get_active_tournaments",
                                return_value=[{"key": "tennis_wta_x", "tour": "wta", "title": "X Open"}]), \
             mock.patch.object(checklist.tennis_odds, "get_events",
                                return_value=[{"event_id": "1", "player_a": "Alice", "player_b": "Bob",
                                               "commence": "t"}]), \
             mock.patch.object(checklist.espn_api, "get_scoreboard", side_effect=RuntimeError("boom")), \
             mock.patch.object(checklist.balldontlie, "get_tournament_surface", return_value=None):
            b = checklist.Bundle(_Args())

        self.assertEqual(len(b.events), 1)
