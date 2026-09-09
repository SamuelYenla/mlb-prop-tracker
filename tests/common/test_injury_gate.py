"""Tests for the generalized, sport-agnostic InjuryGate against synthetic sources.

Uses N=1 (an NFL-shaped single-source situation) and N=2 (MLB-shaped) sources to prove
the "raise if ALL sources are empty" / "blocked if ANY source flags the player" contract
holds regardless of source count -- no MLB- or NFL-specific fetching involved here.
"""
import unittest

from common.injury_gate import InjuryGate


class TestInjuryGateGeneralized(unittest.TestCase):
    def test_two_source_blocks_from_either(self):
        gate = InjuryGate({
            "source_a": [{"name": "Nick Kurtz", "team": "ATH", "reason": "60-Day IL"}],
            "source_b": [{"name": "Aaron Judge", "team": "NYY", "reason": "roster status D60"}],
        })
        r1 = gate.check("Nick Kurtz", "ATH")
        self.assertTrue(r1["blocked"])
        self.assertEqual(r1["sources"], ["source_a"])
        r2 = gate.check("Aaron Judge", "NYY")
        self.assertTrue(r2["blocked"])
        self.assertEqual(r2["sources"], ["source_b"])

    def test_blocked_by_both_sources_lists_both(self):
        gate = InjuryGate({
            "source_a": [{"name": "Nick Kurtz", "team": "ATH", "reason": "a"}],
            "source_b": [{"name": "Nick Kurtz", "team": "ATH", "reason": "b"}],
        })
        r = gate.check("Nick Kurtz", "ATH")
        self.assertTrue(r["blocked"])
        self.assertEqual(set(r["sources"]), {"source_a", "source_b"})

    def test_single_source_gate_still_works(self):
        # the NFL shape: exactly one configured source
        gate = InjuryGate({"espn": [{"name": "Some Player", "team": "KC", "reason": "Questionable"}]})
        self.assertTrue(gate.check("Some Player", "KC")["blocked"])
        self.assertFalse(gate.check("Healthy Player", "KC")["blocked"])
        self.assertEqual(gate.source_count, 1)

    def test_active_player_passes(self):
        gate = InjuryGate({"a": [{"name": "Nick Kurtz", "team": "ATH", "reason": "x"}]})
        self.assertFalse(gate.check("Lawrence Butler", "ATH")["blocked"])

    def test_all_sources_empty_refuses(self):
        with self.assertRaises(RuntimeError):
            InjuryGate({"a": [], "b": []})

    def test_norm_team_injection_handles_aliases(self):
        def norm_team(t):
            return {"OAK": "ATH"}.get(t.upper(), t.upper())

        gate = InjuryGate({"a": [{"name": "Nick Kurtz", "team": "ATH", "reason": "x"}]}, norm_team=norm_team)
        self.assertTrue(gate.check("Nick Kurtz", "OAK")["blocked"])  # alias resolves to same team

    def test_name_normalization_still_applies(self):
        gate = InjuryGate({"a": [{"name": "Luis García Jr.", "team": "NYY", "reason": "x"}]})
        self.assertTrue(gate.check("Luis Garcia", "NYY")["blocked"])  # no accent, no Jr. -- still matches


if __name__ == "__main__":
    unittest.main(verbosity=2)
