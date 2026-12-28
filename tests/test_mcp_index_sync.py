"""Hermetic tests for the MCP zone refresh (member directive 17:39Z addendum 1).

All fetches go through injected fake ``http`` functions or mocked seams — no
test touches the network. Contracts: honest per-source failures, never invent,
dedupe by id/URL, keep unverified when a source is unavailable, atomic write,
dry-run writes nothing.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _bootstrap as H  # noqa: E402

from estacion import mcp_index_sync as sync  # noqa: E402


def _fake_http_ok(payload):
    def http(url, timeout=sync.FETCH_TIMEOUT_S):
        return payload
    return http


def _fake_http_fail(exc=None):
    def http(url, timeout=sync.FETCH_TIMEOUT_S):
        raise exc or OSError("network down")
    return http


CONTENTS_LISTING = [
    {"name": "filesystem", "type": "dir"},
    {"name": "fetch", "type": "dir"},
    {"name": "README.md", "type": "file"},
    {"name": ".github", "type": "dir"},
]


class TestReferenceSource(unittest.TestCase):
    def test_contents_listing_yields_verified_records(self):
        res = sync.fetch_reference_servers(http=_fake_http_ok(CONTENTS_LISTING))
        self.assertEqual(res["status"], "ok")
        ids = [r["id"] for r in res["records"]]
        self.assertIn("mcp-ref-filesystem", ids)
        self.assertIn("mcp-ref-fetch", ids)
        for rec in res["records"]:
            self.assertEqual(rec["status"], "verified")
            self.assertTrue(rec["url"].startswith("https://github.com/modelcontextprotocol/servers/tree/main/src/"))

    def test_dirs_only_and_bounded(self):
        res = sync.fetch_reference_servers(http=_fake_http_ok(CONTENTS_LISTING * 10))
        names = [r["id"] for r in res["records"]]
        self.assertLessEqual(len(names), sync.MAX_PER_SOURCE)  # bounded
        self.assertNotIn("mcp-ref-readme-md", names)  # files skipped

    def test_network_failure_is_honest(self):
        res = sync.fetch_reference_servers(http=_fake_http_fail())
        self.assertEqual(res["status"], "unavailable")
        self.assertIn("OSError", res["detail"])

    def test_bad_payload_is_unavailable_not_invented(self):
        res = sync.fetch_reference_servers(http=_fake_http_ok({"unexpected": "shape"}))
        self.assertEqual(res["status"], "unavailable")


class TestRegistrySource(unittest.TestCase):
    def test_json_listing_yields_unverified_records(self):
        payload = [
            {"name": "Ghidra MCP", "url": "https://example.com/ghidra"},
            {"name": "no-url-entry"},
            {"title": "Title Only MCP", "externalUrl": "https://example.com/title"},
            "garbage-string",
        ]
        res = sync.fetch_registry_search("smithery", "https://smithery.ai/api/servers", http=_fake_http_ok(payload))
        self.assertEqual(res["status"], "ok")
        self.assertEqual(len(res["records"]), 2)  # the two with real names+urls
        for rec in res["records"]:
            self.assertEqual(rec["status"], "unverified")  # listing = existence, not quality

    def test_failure_is_unavailable(self):
        res = sync.fetch_registry_search("mcpso", "https://mcp.so/api/servers", http=_fake_http_fail())
        self.assertEqual(res["status"], "unavailable")

    def test_non_json_is_unavailable(self):
        res = sync.fetch_registry_search("glama", "https://glama.ai/api/mcp/v1/servers", http=_fake_http_ok({"oops": 1}))
        self.assertEqual(res["status"], "unavailable")


def _base_zone():
    return {
        "version": 1,
        "records": [
            {"id": "filesystem-mcp", "capability": "filesystem access", "aliases": [],
             "summary": "s", "keywords": [], "kind": "external",
             "url": "https://github.com/modelcontextprotocol/servers/tree/main/src/filesystem",
             "source": "old source", "verified_at": "2026-01-01", "status": "verified", "ttl_days": 30},
            {"id": "smithery-registry", "capability": "any MCP capability", "aliases": [],
             "summary": "s", "keywords": [], "kind": "external",
             "url": "https://smithery.ai", "redirect": "https://smithery.ai/search?q={query}",
             "source": "smithery.ai", "verified_at": "2026-12-28", "status": "unverified", "ttl_days": 30},
        ],
    }


class TestRefreshMerge(unittest.TestCase):
    def test_adds_new_reference_records(self):
        zone = _base_zone()
        fetched = {"status": "ok", "records": [
            {"id": "mcp-ref-fetch", "capability": "fetch (official MCP reference server)",
             "aliases": ["fetch"], "summary": "s", "keywords": ["fetch"],
             "kind": "external", "url": "https://github.com/modelcontextprotocol/servers/tree/main/src/fetch",
             "source": "github contents API", "verified_at": "2026-12-28", "status": "verified", "ttl_days": 30},
        ]}
        change = sync.refresh(zone["records"], [fetched])
        self.assertEqual(change["added"], ["mcp-ref-fetch"])

    def test_dedupes_by_url_and_confirms_existing(self):
        zone = _base_zone()
        fetched = {"status": "ok", "records": [
            {"id": "mcp-ref-filesystem", "capability": "filesystem (official)",
             "aliases": ["filesystem"], "summary": "s", "keywords": ["filesystem"],
             "kind": "external", "url": "https://github.com/modelcontextprotocol/servers/tree/main/src/filesystem/",
             "source": "github contents API (verified live 2026-12-28)",
             "verified_at": "2026-12-28", "status": "verified", "ttl_days": 30},
        ]}
        change = sync.refresh(zone["records"], [fetched])
        self.assertEqual(change["added"], [])  # same URL (trailing slash folded) — not added
        ids = [r["id"] for r in zone["records"]]
        self.assertNotIn("mcp-ref-filesystem", ids)
        existing = next(r for r in zone["records"] if r["id"] == "filesystem-mcp")
        self.assertEqual(existing["verified_at"], "2026-12-28")  # confirmed -> refreshed
        self.assertIn("contents API", existing["source"])

    def test_unavailable_source_keeps_records_as_is(self):
        zone = _base_zone()
        before = json.dumps(zone, sort_keys=True)
        change = sync.refresh(zone["records"], [{"status": "unavailable", "detail": "down"}])
        self.assertEqual(change["added"], [])
        self.assertEqual(change["updated"], [])
        self.assertEqual(json.dumps(zone, sort_keys=True), before)  # untouched

    def test_never_invents_from_malformed_entries(self):
        zone = _base_zone()
        fetched = {"status": "ok", "records": [
            {"no_url": True},
            {"url": "not-a-url", "id": "x"},
            42,
        ]}
        change = sync.refresh(zone["records"], [fetched])
        self.assertEqual(change["added"], [])

    def test_duplicate_urls_within_one_fetch_collapse(self):
        zone = _base_zone()
        fetched = {"status": "ok", "records": [
            {"id": "a", "capability": "a", "aliases": [], "summary": "s", "keywords": [],
             "kind": "external", "url": "https://same.example.com/x", "source": "s",
             "verified_at": "2026-12-28", "status": "verified", "ttl_days": 30},
            {"id": "b", "capability": "b", "aliases": [], "summary": "s", "keywords": [],
             "kind": "external", "url": "https://same.example.com/x/", "source": "s",
             "verified_at": "2026-12-28", "status": "verified", "ttl_days": 30},
        ]}
        change = sync.refresh(zone["records"], [fetched])
        self.assertEqual(change["added"], ["a"])  # only the first URL survives


class TestRunSyncAndWrite(unittest.TestCase):
    def test_run_sync_reports_per_source(self):
        zone = _base_zone()
        sources = [
            {"id": "ok-source", "fetch": lambda http=None: {"status": "ok", "records": []}},
            {"id": "down-source", "fetch": lambda http=None: {"status": "unavailable", "detail": "403"}},
        ]
        result = sync.run_sync(zone, sources=sources)
        self.assertEqual([r["status"] for r in result["reports"]], ["ok", "unavailable"])
        self.assertEqual(result["change"]["total"], 2)

    def test_atomic_write_and_dry_run_semantics(self):
        zone = _base_zone()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mcp_index.json"
            path.write_text(json.dumps(zone))
            before = path.read_text()
            # dry-run equivalent: refresh without write keeps the file byte-identical
            sync.refresh(zone["records"], [{"status": "unavailable", "detail": "x"}])
            self.assertEqual(path.read_text(), before)
            # real write replaces content atomically and stays valid JSON
            zone["records"].append(dict(zone["records"][0], id="extra"))
            sync.atomic_write_index(path, zone)
            after = json.loads(path.read_text())
            self.assertIn("extra", [r["id"] for r in after["records"]])
            leftovers = [p for p in Path(tmp).iterdir() if p.name.startswith(".mcp_index-")]
            self.assertEqual(leftovers, [])  # no tmp residue


if __name__ == "__main__":
    unittest.main()
