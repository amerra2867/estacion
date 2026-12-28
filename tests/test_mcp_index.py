"""Hermetic tests for the MCP capability index (member directive 17:31Z).

Covers: zone load/validation, resolution priority (exact alias/id > prefix >
keyword overlap, deterministic tie-break), normalization, local-vs-external
records, {query} redirect substitution, TTL staleness, the /mcp/* HTTP routes
(302 Location for browser, JSON face, 404 + registry suggestions) and the
in-package asset contract that ships the zone in wheel+sdist.
"""
import json
import os
import sys
import unittest
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _bootstrap as H  # noqa: E402

from estacion import mcp_index, paths  # noqa: E402

_BASE = None


def setUpModule():
    global _BASE
    _, _BASE = H.get_server()
    H.reset_tier()


def _get(path, headers=None):
    req = urllib.request.Request(_BASE + path, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:  # noqa: PERF203
        return e.code, e.read().decode("utf-8", "replace")


def _get_noredirect(path, headers=None):
    """GET that surfaces 302s instead of following them."""
    req = urllib.request.Request(_BASE + path, headers=headers or {})

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: A002
            return None

    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(req, timeout=15) as r:
            return r.status, dict(r.headers), r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")


class TestZoneLoad(unittest.TestCase):
    def test_zone_loads_with_version_and_records(self):
        data = mcp_index.load_index(refresh=True)
        self.assertIn("version", data)
        self.assertGreater(len(data["records"]), 0)

    def test_every_record_has_required_fields(self):
        for rec in mcp_index.list_records():
            for f in mcp_index.REQUIRED_FIELDS:
                self.assertIn(f, rec, f"{rec.get('id')}: missing {f}")

    def test_invalid_zone_raises_loudly(self):
        import tempfile

        bad = Path(tempfile.mkdtemp(prefix="estacion-mcpidx-bad-")) / "bad-index.json"
        bad.write_text(json.dumps({"version": 1, "records": [{"id": "x"}]}))
        with mock.patch.dict(os.environ, {"ESTACION_MCP_INDEX": str(bad)}):
            with self.assertRaises(ValueError):
                mcp_index.load_index(refresh=True)
        mcp_index.load_index(refresh=True)  # restore the real cache

    def test_zone_assets_are_in_package(self):
        # The data files live inside the package -> they ship in wheel+sdist
        # by construction (estacion/data is under the hatch package dir).
        self.assertTrue(paths.asset_path("data", "mcp_index.json").exists())
        self.assertTrue(paths.asset_path("data", "mcp_index.zone").exists())


class TestResolution(unittest.TestCase):
    def test_member_example_reverse_engineer(self):
        rec = mcp_index.resolve("reverse engineer anything")
        self.assertIsNotNone(rec)
        self.assertEqual(rec["id"], "ghidra-mcp")
        self.assertEqual(rec["kind"], "external")
        self.assertTrue(rec["url"].startswith("https://github.com/LaurieWired/GhidraMCP"))

    def test_member_example_craft(self):
        rec = mcp_index.resolve("craft anything")
        self.assertIsNotNone(rec)
        self.assertEqual(rec["id"], "blender-mcp")

    def test_normalization_ignores_case_and_punctuation(self):
        rec = mcp_index.resolve("  Reverse-Engineer ANYTHING!! ")
        self.assertEqual(rec["id"], "ghidra-mcp")

    def test_exact_id_resolves(self):
        rec = mcp_index.resolve("estacion-skills-shop")
        self.assertEqual(rec["kind"], "local")

    def test_alias_beats_keyword_overlap(self):
        # "blender" is a tier-1 alias of blender-mcp and also a keyword token of
        # other records' alias clouds only via capability text; the alias must win.
        ranked = mcp_index.search("blender")
        self.assertEqual(ranked[0]["id"], "blender-mcp")

    def test_deterministic_tie_break_for_equal_tier(self):
        # "web search" prefix-matches three verified capabilities equally (tier 2);
        # the tie-break is id order, so this is stable across runs.
        rec = mcp_index.resolve("web search")
        self.assertEqual(rec["id"], "brave-search-mcp")

    def test_local_urls_are_paths_externals_are_https(self):
        for rec in mcp_index.list_records():
            if rec["kind"] == "local":
                self.assertTrue(rec["url"].startswith("/"), rec["id"])
            else:
                self.assertTrue(rec["url"].startswith("https://"), rec["id"])

    def test_registry_fallback_substitutes_query(self):
        recs = {r["id"]: r for r in mcp_index.list_records()}
        target = mcp_index.redirect_target(recs["smithery-registry"], "craft a wooden chair")
        self.assertIn("craft+a+wooden+chair", target)  # quote_plus: + = space in query strings
        self.assertEqual(mcp_index.redirect_target(recs["ghidra-mcp"], "x"),
                         "https://github.com/LaurieWired/GhidraMCP")

    def test_unresolved_query_returns_none(self):
        # a token-soup query with zero overlap resolves to nothing at all
        self.assertIsNone(mcp_index.resolve("zqxzqx"))

    def test_staleness_helper(self):
        recs = {r["id"]: r for r in mcp_index.list_records()}
        fresh = dict(recs["ghidra-mcp"])
        self.assertFalse(mcp_index.is_stale(fresh, today=date(2026, 12, 28)))
        old = dict(recs["ghidra-mcp"], verified_at="2026-01-01")
        self.assertTrue(mcp_index.is_stale(old, today=date(2026, 12, 28)))
        broken = dict(recs["ghidra-mcp"], verified_at="not-a-date")
        self.assertTrue(mcp_index.is_stale(broken))


class TestMcpRoutes(unittest.TestCase):
    def test_index_route_lists_zone(self):
        status, body = _get("/mcp/index")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertIn("version", data)
        self.assertGreaterEqual(data["count"], 3)
        self.assertEqual(data["count"], len(data["records"]))

    def test_resolve_found_carries_public_face(self):
        status, body = _get("/mcp/resolve?q=reverse+engineer+anything")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["found"])
        self.assertEqual(data["record"]["id"], "ghidra-mcp")
        self.assertTrue(data["record"]["verified"])
        self.assertNotIn("source", data["record"])  # wire-safe subset only

    def test_resolve_404_carries_registry_suggestions(self):
        status, body = _get("/mcp/resolve?q=zqxzqx")
        self.assertEqual(status, 404)
        data = json.loads(body)
        self.assertFalse(data["found"])
        self.assertGreaterEqual(len(data["suggestions"]), 3)
        for s in data["suggestions"]:
            self.assertIn("{query}", s["redirect"])

    def test_resolve_requires_q(self):
        status, body = _get("/mcp/resolve")
        self.assertEqual(status, 400)

    def test_capability_redirect_302_for_browser(self):
        status, headers, _ = _get_noredirect(
            "/mcp/reverse%20engineer%20anything",
            headers={"Accept": "text/html"},
        )
        self.assertEqual(status, 302)
        self.assertEqual(headers.get("Location"),
                         "https://github.com/LaurieWired/GhidraMCP")

    def test_capability_json_face(self):
        status, body = _get("/mcp/craft%20anything?format=json")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["record"]["id"], "blender-mcp")
        self.assertIn("redirect_to", data)

    def test_capability_redirect_flag_beats_json_face(self):
        status, headers, _ = _get_noredirect(
            "/mcp/craft%20anything?format=json&redirect=1",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(status, 302)
        self.assertEqual(headers.get("Location"),
                         "https://github.com/ahujasid/blender-mcp")

    def test_unknown_capability_404_with_suggestions_json(self):
        status, body = _get("/mcp/zqxzqx?format=json")
        self.assertEqual(status, 404)
        data = json.loads(body)
        self.assertFalse(data["found"])
        self.assertGreaterEqual(len(data["suggestions"]), 3)

    def test_unknown_capability_404_html(self):
        status, body = _get("/mcp/zqxzqx", headers={"Accept": "text/html"})
        self.assertEqual(status, 404)
        self.assertIn("No MCP record", body)

    def test_llms_txt_names_the_index(self):
        status, body = _get("/llms.txt")
        self.assertEqual(status, 200)
        self.assertIn("/mcp/index", body)


class TestLlmRanking(unittest.TestCase):
    """Member directive 17:39Z addendum (2): LLM-ordered resolution with
    deterministic keyword fallback. The model seam is mocked — no network."""

    def test_llm_order_wins_when_parseable(self):
        with mock.patch.object(mcp_index, "_call_model", return_value='["blender-mcp", "ghidra-mcp"]'):
            matches, resolver = mcp_index.ranked_matches("make and reverse stuff")
        self.assertEqual(resolver, "llm")
        self.assertEqual([m["id"] for m in matches], ["blender-mcp", "ghidra-mcp"])

    def test_unknown_ids_filtered_and_deduped(self):
        with mock.patch.object(mcp_index, "_call_model", return_value='["zqxzqx", "ghidra-mcp", "ghidra-mcp"]'):
            matches, resolver = mcp_index.ranked_matches("whatever")
        self.assertEqual(resolver, "llm")
        self.assertEqual([m["id"] for m in matches], ["ghidra-mcp"])

    def test_garbage_reply_falls_back_to_keyword(self):
        # the hermetic stub reply ("hermetic-stub:...") is not a JSON array
        with mock.patch.object(mcp_index, "_call_model", return_value="hermetic-stub:pollinations:x"):
            matches, resolver = mcp_index.ranked_matches("reverse engineer anything")
        self.assertEqual(resolver, "keyword")
        self.assertEqual(matches[0]["id"], "ghidra-mcp")

    def test_lane_failure_falls_back_to_keyword(self):
        def boom(query):
            raise RuntimeError("all free lanes failed")
        with mock.patch.object(mcp_index, "_call_model", side_effect=boom):
            matches, resolver = mcp_index.ranked_matches("craft anything")
        self.assertEqual(resolver, "keyword")
        self.assertEqual(matches[0]["id"], "blender-mcp")

    def test_mode_keyword_forces_deterministic(self):
        with mock.patch.object(mcp_index, "_call_model", return_value='["blender-mcp"]'):
            matches, resolver = mcp_index.ranked_matches("reverse engineer anything", mode="keyword")
        self.assertEqual(resolver, "keyword")
        self.assertEqual(matches[0]["id"], "ghidra-mcp")

    def test_llm_rank_returns_none_on_total_failure(self):
        with mock.patch.object(mcp_index, "_call_model", return_value="no array here at all"):
            self.assertIsNone(mcp_index.llm_rank("anything"))


class TestLlmRoutes(unittest.TestCase):
    def test_resolve_route_returns_ordered_matches_with_mocked_model(self):
        with mock.patch.object(mcp_index, "_call_model", return_value='["exa-mcp", "tavily-mcp"]'):
            status, body = _get("/mcp/resolve?q=web+search&format=json")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["resolver"], "llm")
        self.assertEqual([m["id"] for m in data["matches"]], ["exa-mcp", "tavily-mcp"])
        self.assertEqual(data["record"]["id"], "exa-mcp")  # top match is the record
        self.assertEqual(data["matches"][0]["rank"], 1)

    def test_resolve_route_mode_keyword_is_deterministic(self):
        with mock.patch.object(mcp_index, "_call_model", return_value='["exa-mcp"]'):
            status, body = _get("/mcp/resolve?q=web+search&format=json&mode=keyword")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["resolver"], "keyword")
        self.assertEqual(data["record"]["id"], "brave-search-mcp")  # tie-break order

    def test_capability_route_json_face_carries_matches(self):
        with mock.patch.object(mcp_index, "_call_model", return_value='["blender-mcp"]'):
            status, body = _get("/mcp/craft%20anything?format=json")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["resolver"], "llm")
        self.assertEqual(data["matches"][0]["id"], "blender-mcp")

    def test_resolve_route_still_falls_back_hermetically(self):
        # no model mock: the bootstrap's stub reply is unparseable -> keyword
        status, body = _get("/mcp/resolve?q=reverse+engineer+anything&format=json")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["resolver"], "keyword")
        self.assertEqual(data["record"]["id"], "ghidra-mcp")


if __name__ == "__main__":
    unittest.main()
