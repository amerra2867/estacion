"""Phase 2 tests: cost-adaptive routing, feedback loop, chain config, wallet
honesty, trail persistence, CLI + x402 stub client. Ported from upstream
test_estacion_cost_adaptive / test_estacion_feedback / test_estacion_chain_config /
test_estacion_wallet with pytest -> unittest conversion."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _bootstrap as _H  # noqa: E402,F401  (temp data dir + stub lanes before estacion imports)

import estacion.cost_adaptive as ca  # noqa: E402
import estacion.feedback as fb  # noqa: E402
from estacion import backends as bk  # noqa: E402
from estacion.config import (  # noqa: E402
    BASE_SEPOLIA_RPC_DEFAULT,
    CHAIN_ID_BASE_SEPOLIA,
    NETWORK_SEPOLIA,
    _reset_cache,
    active_chain,
)
from estacion.feedback import FeedbackRecord, log_feedback, recent_accuracy  # noqa: E402
from estacion.wallet import wallet_from_env  # noqa: E402


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)


class TestAdaptivePreferences(TempDirCase):
    BASE = ["pollinations", "opencode-free", "local"]

    def _patch_dir(self):
        d = self.tmp / "estacion_feedback"
        d.mkdir(exist_ok=True)
        return patch.object(ca, "_FEEDBACK_DIR", d)

    def _write(self, records):
        d = self.tmp / "estacion_feedback"
        d.mkdir(parents=True, exist_ok=True)
        (d / "feedback.jsonl").write_text("\n".join(json.dumps(r) for r in records))

    def test_falls_back_when_no_data(self):
        with self._patch_dir():
            self.assertEqual(ca.adaptive_preferences(self.BASE), self.BASE)

    def test_falls_back_when_insufficient_data(self):
        self._write([
            {"backend": "pollinations", "success": True, "actual_cost_usd": 0.0,
             "latency_ms": 100, "query_type": "code"}
        ] * 5)
        with self._patch_dir():
            self.assertEqual(ca.adaptive_preferences(self.BASE), self.BASE)

    def test_ranks_by_success_rate(self):
        records = []
        for _ in range(10):
            records.append({"backend": "pollinations", "success": True,
                            "actual_cost_usd": 0.0, "latency_ms": 100, "query_type": "code"})
            records.append({"backend": "opencode-free", "success": False,
                            "actual_cost_usd": 0.0, "latency_ms": 100, "query_type": "code"})
        self._write(records)
        with self._patch_dir():
            result = ca.adaptive_preferences(self.BASE, query_type="code")
        self.assertEqual(result[0], "pollinations")
        self.assertIn("opencode-free", result)
        self.assertIn("local", result)

    def test_query_type_filter_insufficient(self):
        self._write([
            {"backend": "pollinations", "success": True, "actual_cost_usd": 0.0,
             "latency_ms": 100, "query_type": "creative"}
        ] * 12)
        with self._patch_dir():
            result = ca.adaptive_preferences(self.BASE, query_type="code")
        self.assertEqual(result, self.BASE)

    def test_excluded_backend_absent(self):
        records = [{"backend": "pollinations", "success": True,
                    "actual_cost_usd": 0.0, "latency_ms": 100, "query_type": "code"}] * 12
        self._write(records)
        with self._patch_dir():
            result = ca.adaptive_preferences(self.BASE, query_type="code", exclude={"pollinations"})
        self.assertNotIn("pollinations", result)


class TestFeedbackLoop(TempDirCase):
    def _patch(self):
        d = self.tmp / "estacion_feedback"
        d.mkdir(exist_ok=True)
        p1 = patch.object(fb, "_FEEDBACK_DIR", d)
        p2 = patch.object(fb, "_FEEDBACK_FILE", d / "feedback.jsonl")
        p1.start()
        p2.start()
        self.addCleanup(p1.stop)
        self.addCleanup(p2.stop)
        return d

    def _rec(self, backend="pollinations", success=True, cost=0.0, latency=500.0):
        return FeedbackRecord(
            query="test query", query_type="factual", backend=backend,
            model=backend, estimated_cost_usd=0.0, actual_cost_usd=cost,
            latency_ms=latency, success=success,
        )

    def test_roundtrip(self):
        d = self._patch()
        log_feedback(self._rec())
        d2 = json.loads((d / "feedback.jsonl").read_text().splitlines()[-1])
        self.assertEqual(d2["backend"], "pollinations")
        self.assertTrue(d2["success"])
        self.assertIn("timestamp", d2)

    def test_fitness_bounds(self):
        self.assertLessEqual(self._rec().fitness_score(), 1.0)
        self.assertEqual(self._rec(success=False).fitness_score(), 0.0)

    def test_recent_accuracy(self):
        self._patch()
        for _ in range(4):
            log_feedback(self._rec(success=True))
        log_feedback(self._rec(success=False))
        self.assertAlmostEqual(recent_accuracy("pollinations", window=10), 0.8)

    def test_never_raises(self):
        # feedback logging is best-effort by contract (Onion fallback):
        # an unwritable target must produce a warning, never an exception.
        with patch.object(fb, "_FEEDBACK_FILE", Path("/proc/nonexistent-dir/x.jsonl")):
            try:
                log_feedback(self._rec())
            except Exception as exc:
                self.fail(f"log_feedback raised; must be best-effort: {exc}")


class TestChainConfig(unittest.TestCase):
    def tearDown(self):
        _reset_cache()

    def test_default_is_sepolia(self):
        _reset_cache()
        with patch.dict(os.environ, {}, clear=True):
            _reset_cache()
            chain = active_chain()
        self.assertEqual(chain.name, "sepolia")
        self.assertEqual(chain.chain_id, CHAIN_ID_BASE_SEPOLIA)
        self.assertEqual(chain.network, NETWORK_SEPOLIA)

    def test_env_override_mainnet(self):
        with patch.dict(os.environ, {"ESTACION_CHAIN": "mainnet"}, clear=False):
            _reset_cache()
            chain = active_chain()
        self.assertEqual(chain.name, "mainnet")

    def test_rpc_default(self):
        _reset_cache()
        self.assertTrue(BASE_SEPOLIA_RPC_DEFAULT.startswith("https://"))


class TestWalletUnsetHonesty(unittest.TestCase):
    """The two operator env vars must stay UNSET; wallet_from_env -> None."""

    def test_unset_returns_none(self):
        env = {k: v for k, v in os.environ.items()
               if k not in ("ESTACION_WALLET_ADDRESS", "ESTACION_WALLET_PRIVATE_KEY")}
        with patch.dict(os.environ, env, clear=True):
            self.assertIsNone(wallet_from_env())

    def test_env_roundtrip_when_member_sets_them(self):
        with patch.dict(os.environ, {
            "ESTACION_WALLET_ADDRESS": "0xabc",
            "ESTACION_WALLET_PRIVATE_KEY": "0xkey",
        }):
            w = wallet_from_env()
        self.assertIsNotNone(w)
        self.assertEqual(w.address, "0xabc")
        self.assertEqual(w.network, NETWORK_SEPOLIA)


class TestBackendsTable(unittest.TestCase):
    def test_all_lanes_free(self):
        for name, cost in bk.COST_PER_1K.items():
            self.assertEqual(cost, 0.0, f"lane {name} must cost 0 in this office")

    def test_preferences_cover_five_types(self):
        from estacion.classifier import QueryType

        for t in QueryType:
            self.assertIn(t.value, bk.BACKEND_PREFERENCES)
            self.assertTrue(bk.BACKEND_PREFERENCES[t.value])

    def test_opencode_family_default_is_a_listed_free_model(self):
        # Issue #36: the default must be a listed FREE opencode model, not a
        # paid id (paid ids spend on the office key and vanish without a key).
        import importlib.util

        src = Path(bk.__file__)
        with patch.dict(os.environ):
            os.environ.pop("ESTACION_OPENCODE_FAMILY", None)
            spec = importlib.util.spec_from_file_location("estacion_backends_default_probe", src)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        self.assertEqual(mod._OPENCODE_FAMILY, "opencode/deepseek-v4.1-flash-free")
        self.assertTrue(mod._OPENCODE_FAMILY.endswith("-free"))
        config_md = (src.parent.parent / "docs" / "CONFIG.md").read_text(encoding="utf-8")
        self.assertIn(f"| `ESTACION_OPENCODE_FAMILY` | `{mod._OPENCODE_FAMILY}` |", config_md)


if __name__ == "__main__":
    unittest.main()
