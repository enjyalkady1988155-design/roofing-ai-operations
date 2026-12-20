import unittest
from engine import Lead, contact_gate, dedupe, evaluate, score_lead, AuditLog, verify_audit
import tempfile, pathlib

def proven(**kw):
    base = dict(lead_id="T1", name="Demo", phone="555-010-9999",
                email="contact@example.com", source="website_form",
                source_detail="form v2", consent_status="proven",
                consent_evidence="sub-1", owner="owner-a")
    base.update(kw); return Lead(**base)

class Gate(unittest.TestCase):
    def test_kill_switch_default_blocks_even_proven(self):
        ok, why = contact_gate(proven(), set(), set())  # default ON
        self.assertFalse(ok); self.assertEqual(why, "BLOCKED_KILL_SWITCH_ON")
    def test_proven_allowed_only_when_kill_off(self):
        ok, why = contact_gate(proven(), set(), set(), kill_switch=False)
        self.assertTrue(ok); self.assertEqual(why, "ALLOWED_HUMAN_MAY_CONTACT")
    def test_unproven_blocked(self):
        ok, why = contact_gate(proven(consent_status="unproven"), set(), set(), kill_switch=False)
        self.assertFalse(ok); self.assertEqual(why, "BLOCKED_CONSENT_UNPROVEN")
    def test_missing_evidence_blocked(self):
        ok, why = contact_gate(proven(consent_evidence=""), set(), set(), kill_switch=False)
        self.assertFalse(ok); self.assertEqual(why, "BLOCKED_CONSENT_EVIDENCE_MISSING")
    def test_suppression_beats_proven(self):
        ok, why = contact_gate(proven(), {"5550109999"}, set(), kill_switch=False)
        self.assertFalse(ok); self.assertEqual(why, "BLOCKED_SUPPRESSED")
    def test_opted_out_blocked(self):
        ok, why = contact_gate(proven(consent_status="opted_out"), set(), set(), kill_switch=False)
        self.assertFalse(ok); self.assertEqual(why, "BLOCKED_OPTED_OUT")

class DedupeScore(unittest.TestCase):
    def test_duplicate_phone_formats(self):
        a = proven(lead_id="A"); b = proven(lead_id="B", phone="+1 (555) 010-9999", email="contact@example.com")
        uniq, dups = dedupe([a, b])
        self.assertEqual(len(uniq), 1); self.assertEqual(dups[0][1], "A")
    def test_hot_and_cold(self):
        hot = score_lead(proven(service="replacement", urgency="this_week",
                                roof_age_years="22", decision_maker="yes"))
        cold = score_lead(proven(service="gutter", urgency="planning",
                                 roof_age_years="3", consent_status="unproven", email=""))
        self.assertEqual(hot.tier, "hot"); self.assertEqual(cold.tier, "cold")
    def test_sensitive_goes_human(self):
        l = proven(notes="mentions attorney, very angry")
        evaluate([l], set(), set(), kill_switch=False)
        self.assertEqual(l.status, "human_review")
    def test_unowned_flagged(self):
        l = proven(owner=""); evaluate([l], set(), set(), kill_switch=False)
        self.assertIn("UNOWNED", l.flags)

class Audit(unittest.TestCase):
    def test_hash_chain(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "a.jsonl"; log = AuditLog(p)
            log.write("x", {"n": 1}); log.write("y", {"n": 2})
            self.assertTrue(verify_audit(p))

if __name__ == "__main__":
    unittest.main()
