"""Behavioral checks for the local candidate; fixtures are not model outputs."""
import json
import unittest
from route_policy import choose_response, REFUSAL

class RoutePolicyTests(unittest.TestCase):
    def setUp(self):
        self.row = {"baseline_evidence": [{"doc_id":"d1", "text":"The road closed because of floods. The evidence is insufficient for a date."}]}
        self.citation = {"doc_id":"d1", "quote":"The road closed because of floods."}
        self.reader = json.dumps({"evidence":[self.citation], "status":"supported", "answer_en":"floods"})
        self.refusal = json.dumps({"evidence":[self.citation], "status":"insufficient", "answer_en":""})
    def run_route(self, raw, state="ok", capped=False, truncated=False):
        return choose_response(self.row, {"raw":raw, "execution_state":state,
            "generation":{"hit_token_limit":capped,"evidence_truncated":truncated}}, self.reader)
    def test_explicit_cited_empty_refusal(self):
        out = self.run_route(self.refusal)
        self.assertEqual(out["raw"], REFUSAL)
        self.assertEqual(out["source_raw"], self.refusal)
        self.assertFalse(out["fallback_used"])
        self.assertTrue(out["normalized"])
    def test_valid_outputs_unchanged(self):
        for raw in (self.reader, REFUSAL):
            with self.subTest(raw=raw):
                out = self.run_route(raw)
                self.assertEqual(out["raw"], raw)
                self.assertEqual(out["route"], "relation")
    def test_nonempty_answer_is_conflict(self):
        for answer in ("floods", " "):
            value = json.loads(self.refusal); value["answer_en"] = answer
            self.assertFalse(self.run_route(json.dumps(value))["normalized"])
    def test_duplicate_keys_not_repaired(self):
        raw = self.refusal[:-1] + ',"answer_en":""}'
        out = self.run_route(raw)
        self.assertFalse(out["normalized"])
        self.assertTrue(out["fallback_used"])
    def test_unknown_duplicate_and_forged_citations(self):
        bad = [[{"doc_id":"missing","quote":"The road closed because of floods."}],
               [self.citation,self.citation], [{"doc_id":"d1","quote":"invented"}],
               [{"doc_id":"d1","quote":""}], [{"doc_id":"d1","quote":42}],
               [{**self.citation,"extra":"x"}], [self.citation]*4]
        for citations in bad:
            with self.subTest(citations=citations):
                raw = json.dumps({"evidence":citations,"status":"insufficient","answer_en":""})
                self.assertFalse(self.run_route(raw)["normalized"])
    def test_insufficient_word_does_not_trigger(self):
        raw = json.dumps({"evidence":[{"doc_id":"d1","quote":"The evidence is insufficient for a date."}],"status":"supported","answer_en":"insufficient"})
        self.assertEqual(self.run_route(raw)["raw"], raw)
        self.assertFalse(self.run_route(raw)["normalized"])
    def test_limits_and_truncated_evidence_block_normalization(self):
        self.assertFalse(self.run_route(self.refusal,capped=True)["normalized"])
        self.assertFalse(self.run_route(self.refusal,truncated=True)["normalized"])
    def test_failed_execution_never_falls_back(self):
        for state in ("error", "interrupted", "not_started"):
            out = self.run_route(self.refusal,state=state)
            self.assertFalse(out["fallback_used"])
            self.assertIsNone(out["structural"])
    def test_regular_invalid_uses_saved_reader(self):
        out = self.run_route("{broken")
        self.assertEqual(out["raw"], self.reader)
        self.assertEqual(out["route"], "reader")
    def test_nonfinite_values_are_not_repaired(self):
        self.assertFalse(self.run_route(self.refusal.replace('"answer_en": ""','"answer_en": NaN'))["normalized"])
    def test_schema_and_order_not_relaxed(self):
        for value in ({"status":"insufficient","evidence":[self.citation],"answer_en":""},
                      {"evidence":[self.citation],"status":"insufficient","answer_en":"","extra":1}):
            self.assertFalse(self.run_route(json.dumps(value))["normalized"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
