"""
Run:  python -m unittest discover -s tests -t . -p 'test_*.py' -v

Skeleton coverage for the CFB module's pure parsing/normalization logic -- offline, no
network, no fixture files. Payloads below are minimal hand-built JSON/HTML matching the
shapes documented in sports/cfb/espn_api.py's and injuries.py's docstrings (verified live
during the 2026-09-03 build), not captured real API responses. Player/school names in the
RotoWire-shaped fixtures are synthetic placeholders, not real people; team names in the
short-name-matching tests are real FBS programs (needed to test real disambiguation logic).
"""
import unittest

from sports.cfb import espn_api, injuries, odds
from sports.cfb import teams as cfb_teams


class TestTeamNormalization(unittest.TestCase):
    def test_full_names_and_abbrs_resolve(self):
        self.assertEqual(cfb_teams.norm_team("ALA"), "ALA")
        self.assertEqual(cfb_teams.norm_team("Alabama Crimson Tide"), "ALA")

    def test_odds_api_naming_aliases(self):
        # Real mismatches found live 2026-09-03 by diffing every americanfootball_ncaaf event
        # team name against the ESPN FBS list -- same bug class as hard rule 3.
        for alias, canon in [
            ("Appalachian State Mountaineers", "APP"),
            ("Hawaii Rainbow Warriors", "HAW"),
            ("Louisiana Ragin Cajuns", "UL"),
            ("Sam Houston State Bearkats", "SHSU"),
            ("San Jose State Spartans", "SJSU"),
            ("Southern Mississippi Golden Eagles", "USM"),
            ("UMass Minutemen", "MASS"),
        ]:
            self.assertEqual(cfb_teams.norm_team(alias), canon, alias)

    def test_unknown_raises(self):
        with self.assertRaises(ValueError):
            cfb_teams.norm_team("XYZ")

    def test_every_team_has_espn_id(self):
        # a missing id here would silently break roster/schedule pulls for that team --
        # more valuable here than for NFL/MLB given ~138 teams vs. 32/30.
        for abbr in cfb_teams.FULL_NAMES:
            self.assertIsInstance(cfb_teams.espn_id(abbr), int)

    def test_short_name_disambiguates_real_collisions(self):
        # "Miami" and "Missouri" are genuinely ambiguous by naive string-prefix matching
        # (Miami (OH) RedHawks / Missouri State Bears both start with the shorter name) --
        # verified live that ESPN's `location` field + exact matching resolves both
        # correctly, unlike a startswith() check which was tried first and was wrong.
        self.assertEqual(cfb_teams.norm_short_name("Miami"), "MIA")
        self.assertEqual(cfb_teams.norm_short_name("Missouri"), "MIZ")
        self.assertEqual(cfb_teams.norm_short_name("California"), "CAL")

    def test_short_name_apostrophe_insensitive(self):
        # RotoWire spells it plain "Hawaii"; ESPN's location field has "Hawai'i".
        self.assertEqual(cfb_teams.norm_short_name("Hawaii"), "HAW")

    def test_short_name_unknown_returns_none_not_raise(self):
        # RotoWire's feed isn't FBS-scoped -- a non-FBS mention must be a soft skip.
        self.assertIsNone(cfb_teams.norm_short_name("Duquesne"))


class TestScheduleParsing(unittest.TestCase):
    def test_parses_home_away_and_skips_malformed(self):
        payload = {"events": [
            {"id": "1", "date": "2026-09-05T16:00Z", "competitions": [{
                "venue": {"fullName": "Test Stadium"},
                "competitors": [
                    {"homeAway": "home", "team": {"abbreviation": "ALA"}},
                    {"homeAway": "away", "team": {"abbreviation": "AUB"}},
                ],
            }]},
            {"id": "2", "date": "2026-09-05T16:00Z", "competitions": [{"competitors": []}]},
        ]}
        games = espn_api.parse_schedule(payload)
        self.assertEqual(len(games), 1)
        self.assertEqual(games[0]["home"], "ALA")
        self.assertEqual(games[0]["away"], "AUB")

    def test_skips_non_fbs_opponent(self):
        # a real, expected case -- an FCS/D2 cross-division game -- not a bug.
        payload = {"events": [{"id": "1", "date": "2026-09-05T16:00Z", "competitions": [{
            "competitors": [
                {"homeAway": "home", "team": {"abbreviation": "ALA"}},
                {"homeAway": "away", "team": {"abbreviation": "NOT-A-REAL-FBS-TEAM"}},
            ],
        }]}]}
        self.assertEqual(espn_api.parse_schedule(payload), [])


class TestRosterParsing(unittest.TestCase):
    def test_returns_identity_only_no_blocked_fields(self):
        # CFB's parse_roster deliberately computes no blocked/block_reason -- that data
        # source is empty (see espn_api.py's module docstring); RotoWire is the real source.
        payload = {"team": {"athletes": [
            {"id": "1", "fullName": "Test Player", "position": {"abbreviation": "WR"},
             "headshot": {"href": "https://example.invalid/x.png"}},
        ]}}
        rows = espn_api.parse_roster(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "Test Player")
        self.assertNotIn("blocked", rows[0])
        self.assertNotIn("on_active_roster", rows[0])


class TestRotoWireInjuryParsing(unittest.TestCase):
    def _entry(self, player, headline, team_short, pos="WR", inj="Undisclosed",
               date="September 2, 2026", news=None):
        news = news or headline
        return f'''<div class="news-update is-injured">
          <div class="news-update__top">
            <img class="news-update__logo" src="x" alt="{team_short}">
            <div class="news-update__playerhead"><a class="news-update__player-link" href="/x">{player}</a><a target="_blank" class="news-update__headline" href="/x">{headline}</a></div>
          </div>
          <div class="news-update__meta"><div><b class="news-update__pos">{pos}</b><a href="/x">{team_short}</a></div><div class="news-update__inj">{inj}</div></div>
          <div class="news-update__main">
            <div class="news-update__timestamp">{date}</div>
            <div class="news-update__news">{news}</div>
            <div class="news-update__analysis"><b>ANALYSIS</b><br><a href="/subscribe/">Subscribe now</a> to instantly reveal our take on this news.</div>
          </div>
        </div>'''

    def test_out_for_season_blocks(self):
        html = self._entry("Test Player", "Will miss rest of 2026 season", "Alabama",
                            news="Player is out for the rest of the 2026 season.")
        rows = injuries.parse_rotowire_injuries(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "Test Player")
        self.assertEqual(rows[0]["team"], "ALA")

    def test_out_for_bare_headline_blocks(self):
        # RotoWire headlines use bare "Out for 2026" / "Out vs. Opponent" as often as fuller
        # season-ending phrasing -- verified live; a narrower phrase list missed these.
        html = self._entry("Test Kicker", "Out for 2026", "Alabama", pos="K")
        rows = injuries.parse_rotowire_injuries(html)
        self.assertEqual(len(rows), 1)

    def test_questionable_does_not_block(self):
        html = self._entry("Test Player 2", "Questionable for opener", "Alabama",
                            news="Player is questionable for the opener.")
        rows = injuries.parse_rotowire_injuries(html)
        self.assertEqual(rows, [], "Questionable players routinely play -- must not be blocked")

    def test_not_listed_on_depth_chart_does_not_block(self):
        # ambiguous headline (could be a healthy scratch, not necessarily injury-related) --
        # deliberately left unmatched, same over-filtering concern as "Questionable".
        html = self._entry("Test Player 3", "Not listed on Week 1 depth chart", "Alabama")
        self.assertEqual(injuries.parse_rotowire_injuries(html), [])

    def test_non_fbs_team_skipped(self):
        html = self._entry("Test Player 4", "Out for the season", "NotARealSchool")
        self.assertEqual(injuries.parse_rotowire_injuries(html), [])

    def test_suspended_blocks(self):
        html = self._entry("Test Player 5", "Suspended indefinitely", "Michigan State",
                            inj="Suspension")
        rows = injuries.parse_rotowire_injuries(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["team"], "MSU")


class TestOddsMarkets(unittest.TestCase):
    def test_anytime_td_is_yesno_not_a_line_market(self):
        self.assertIn("anytime_td", odds.YESNO_MARKETS)
        self.assertIn("anytime_td", odds.MARKETS)
        for key in odds.MARKETS:
            if key != "anytime_td":
                self.assertNotIn(key, odds.YESNO_MARKETS)

    def test_sport_key_is_ncaaf(self):
        self.assertEqual(odds.SPORT, "americanfootball_ncaaf")

    def test_ml_is_a_team_market(self):
        self.assertIn("ml", odds.TEAM_MARKETS)
        self.assertEqual(odds.MARKETS["ml"], "h2h")

    def test_parse_h2h_produces_one_entry_per_team(self):
        payload = {"bookmakers": [{"key": "testbook", "markets": [{"key": "h2h", "outcomes": [
            {"name": "Alabama Crimson Tide", "price": -300},
            {"name": "Auburn Tigers", "price": 250},
        ]}]}]}
        result = odds.parse_event_props(payload)
        self.assertEqual(set(result.keys()), {("ALA", "ml"), ("AUB", "ml")})
        ala = result[("ALA", "ml")][0]
        self.assertEqual(ala["yes_price"], -300)
        self.assertEqual(ala["no_price"], 250)


class TestHeadToHead(unittest.TestCase):
    """espn_api.parse_head_to_head -- real, added 2026-09-08. Same shape as NFL's."""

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
            self._event("2025-11-30T20:00Z", "AUB", "ALA", 20, 27),
            self._event("2025-09-06T20:00Z", "AUB", "GA", 10, 30),  # different opponent
            self._event("2026-11-28T20:00Z", "AUB", "ALA", 14, 21, completed=False),  # not final
        ]}
        rows = espn_api.parse_head_to_head(payload, "ALA", limit=5)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["date"], "2025-11-30")
        self.assertEqual(rows[0]["winner"], "away")


if __name__ == "__main__":
    unittest.main()
