"""Classifier + x402 stub tests (ported from upstream test_estacion.py, test_estacion_x402.py)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _bootstrap as _H  # noqa: E402,F401  (temp data dir + stub lanes before estacion imports)

from estacion.classifier import QueryClassifier, QueryType  # noqa: E402
from estacion.router import MARKUP_PCT, EstacionRouter  # noqa: E402
from estacion.x402_stub import PaymentProof, X402StubFacilitator  # noqa: E402


class TestClassifier(unittest.TestCase):
    def setUp(self):
        self.c = QueryClassifier()

    def test_five_types(self):
        self.assertEqual(len(QueryType), 5)

    def test_factual(self):
        self.assertEqual(self.c.classify("what is the capital of France"), QueryType.FACTUAL)

    def test_code(self):
        self.assertEqual(
            self.c.classify("write a python function to reverse a string"),
            QueryType.CODE,
        )

    def test_creative(self):
        self.assertEqual(self.c.classify("write a poem about the sea"), QueryType.CREATIVE)

    def test_scores_sum_plausible(self):
        qtype, scores = self.c.classify_with_score("explain how MAP-Elites works")
        self.assertTrue(all(v >= 0 for v in scores.values()))
        self.assertIn(qtype.value, [t.value for t in QueryType])

    def test_empty_is_factual(self):
        self.assertEqual(self.c.classify(""), QueryType.FACTUAL)


class TestRouterExplain(unittest.TestCase):
    def test_explain_no_backend_call(self):
        r = EstacionRouter()
        ex = r.explain_routing("write a python script to sort files")
        self.assertIn("classified_type", ex)
        self.assertIn("selected_backend", ex)
        self.assertIn("markup_usd", ex)
        self.assertEqual(ex["markup_usd"], round(ex["estimated_cost_usd"] * MARKUP_PCT, 4))

    def test_transparent_pricing_shape(self):
        # answer() needs a backend; its shape is covered in server tests. Here: markup math only.
        cost = 0.001
        self.assertAlmostEqual(cost + cost * MARKUP_PCT, 0.0012, places=9)


class TestX402Stub(unittest.TestCase):
    def setUp(self):
        self.f = X402StubFacilitator()

    def _proof(self, nonce):
        return PaymentProof(nonce=nonce, tx_hash="0xdeadbeef", signature="sig", timestamp="now")

    def test_create_and_verify(self):
        req = self.f.create_requirements("/answer", 0.001)
        self.assertEqual(req.price, 0.001)
        res = self.f.verify(self._proof(req.nonce), 0.001)
        self.assertTrue(res["valid"])

    def test_unknown_nonce_rejected(self):
        res = self.f.verify(self._proof("nonexistent"), 0.001)
        self.assertFalse(res["valid"])

    def test_replay_blocked(self):
        req = self.f.create_requirements("/answer", 0.001)
        first = self.f.verify(self._proof(req.nonce), 0.001)
        second = self.f.verify(self._proof(req.nonce), 0.001)
        self.assertTrue(first["valid"])
        self.assertFalse(second["valid"])
        self.assertIn("replay", second["error"])

    def test_missing_tx_hash_rejected(self):
        req = self.f.create_requirements("/answer", 0.001)
        proof = PaymentProof(nonce=req.nonce, tx_hash="", signature="", timestamp="")
        res = self.f.verify(proof, 0.001)
        self.assertFalse(res["valid"])

    def test_requirements_serialize(self):
        req = self.f.create_requirements("/?q=test", 0.001)
        d = req.to_dict()
        for key in ("price", "currency", "network", "recipient", "resource", "nonce"):
            self.assertIn(key, d)


if __name__ == "__main__":
    unittest.main()
