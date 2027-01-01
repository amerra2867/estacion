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


# The shapes below are the real payloads, captured live on 2026-12-31 from
# registry.modelcontextprotocol.io and mcp.so's sitemap section.
OFFICIAL_REGISTRY_PAYLOAD = {
    "servers": [
        {"server": {"name": "ac.anticheat/ocean-anticheat", "title": "Ocean Anti-Cheat",
                    "description": "Look up scanned players.",
                    "websiteUrl": "https://anticheat.ac/docs/api/mcp",
                    "repository": {"url": "https://github.com/ac/ocean"},
                    "remotes": [{"type": "streamable-http", "url": "https://api.anticheat.ac/mcp"}]},
         "_meta": {"io.modelcontextprotocol.registry/official": {"status": "active"}}},
        {"server": {"name": "io.github.example/only-repo",
                    "repository": {"url": "https://github.com/example/x"}}},
        {"server": {"name": "no-url-here", "title": "No URL"}},
        "garbage",
    ],
    "metadata": {"count": 4},
}

SITEMAP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://mcp.so/</loc></url>
  <url><loc>https://mcp.so/servers/sequentialthinking</loc></url>
  <url><loc>https://mcp.so/servers/scrapling</loc></url>
  <url><loc>https://mcp.so/cli/open-interpreter</loc></url>
  <url><loc>https://mcp.so/servers/nested/child</loc></url>
</urlset>
"""


def _fake_text_ok(payload):
    def http(url, timeout=sync.FETCH_TIMEOUT_S):
        return payload
    return http


class TestOfficialRegistrySource(unittest.TestCase):
    def test_published_entries_yield_verified_records(self):
        res = sync.fetch_registry_search(
            "official MCP registry", sync.OFFICIAL_REGISTRY_URL,
            http=_fake_http_ok(OFFICIAL_REGISTRY_PAYLOAD), record_status="verified")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(len(res["records"]), 2)  # the two entries with a real name and url
        first = res["records"][0]
        self.assertEqual(first["url"], "https://anticheat.ac/docs/api/mcp")  # websiteUrl wins
        self.assertIn("Ocean Anti-Cheat", first["capability"])
        self.assertEqual(first["status"], "verified")  # an authoritative registry publishes the entry
        self.assertEqual(res["records"][1]["url"], "https://github.com/example/x")  # repository fallback
        for rec in res["records"]:
            self.assertTrue(rec["url"].startswith("http"))

    def test_ids_are_stable_and_namespace_folded(self):
        res = sync.fetch_registry_search(
            "official MCP registry", sync.OFFICIAL_REGISTRY_URL,
            http=_fake_http_ok(OFFICIAL_REGISTRY_PAYLOAD), record_status="verified")
        ids = [r["id"] for r in res["records"]]
        self.assertIn("registry-official-mcp-registry-ac-anticheat-ocean-anticheat", ids)
        for rec in res["records"]:
            self.assertTrue(rec["id"].startswith("registry-official-mcp-registry-"))

    def test_entry_without_any_url_is_skipped(self):
        res = sync.fetch_registry_search(
            "official MCP registry", sync.OFFICIAL_REGISTRY_URL,
            http=_fake_http_ok(OFFICIAL_REGISTRY_PAYLOAD), record_status="verified")
        urls = [r["url"] for r in res["records"]]
        self.assertNotIn("no-url-here", [r["capability"] for r in res["records"]])
        self.assertEqual(len(urls), 2)

    def test_payload_without_servers_key_is_unavailable(self):
        res = sync.fetch_registry_search(
            "official MCP registry", sync.OFFICIAL_REGISTRY_URL,
            http=_fake_http_ok({"metadata": {}}), record_status="verified")
        self.assertEqual(res["status"], "unavailable")

    def test_network_failure_is_honest(self):
        res = sync.fetch_registry_search(
            "official MCP registry", sync.OFFICIAL_REGISTRY_URL, http=_fake_http_fail())
        self.assertEqual(res["status"], "unavailable")
        self.assertIn("OSError", res["detail"])


class TestSitemapSource(unittest.TestCase):
    def test_server_pages_yield_unverified_records(self):
        res = sync.fetch_sitemap_servers("mcpso", sync.MCPSO_SITEMAP_URL, http=_fake_text_ok(SITEMAP_XML))
        self.assertEqual(res["status"], "ok")
        self.assertEqual(len(res["records"]), 2)  # only the two /servers/ pages
        for rec in res["records"]:
            self.assertEqual(rec["status"], "unverified")  # a listing proves existence, not quality
        urls = [r["url"] for r in res["records"]]
        self.assertIn("https://mcp.so/servers/sequentialthinking", urls)
        self.assertNotIn("https://mcp.so/cli/open-interpreter", urls)

    def test_nested_paths_are_skipped(self):
        res = sync.fetch_sitemap_servers("mcpso", sync.MCPSO_SITEMAP_URL, http=_fake_text_ok(SITEMAP_XML))
        self.assertNotIn("https://mcp.so/servers/nested/child", [r["url"] for r in res["records"]])

    def test_bounded(self):
        many = SITEMAP_XML.replace("</urlset>", "".join(
            f"<url><loc>https://mcp.so/servers/s{i}</loc></url>" for i in range(100)) + "</urlset>")
        res = sync.fetch_sitemap_servers("mcpso", sync.MCPSO_SITEMAP_URL, http=_fake_text_ok(many))
        self.assertLessEqual(len(res["records"]), sync.MAX_PER_SOURCE)

    def test_cap_spreads_over_the_listing_not_the_first_corner(self):
        many = SITEMAP_XML.replace("</urlset>", "".join(
            f"<url><loc>https://mcp.so/servers/s{i:03d}</loc></url>" for i in range(100)) + "</urlset>")
        res = sync.fetch_sitemap_servers("mcpso", sync.MCPSO_SITEMAP_URL, http=_fake_text_ok(many))
        urls = [r["url"] for r in res["records"]]
        self.assertEqual(len(urls), sync.MAX_PER_SOURCE)
        generated = [f"https://mcp.so/servers/s{i:03d}" for i in range(100)]
        positions = [generated.index(u) for u in urls if u in generated]
        self.assertTrue(positions)  # some generated entries were sampled
        self.assertLess(min(positions), 10)  # the sample starts near the head
        self.assertGreater(max(positions) - min(positions), 50)  # and spans the listing

    def test_sample_is_deterministic(self):
        many = SITEMAP_XML.replace("</urlset>", "".join(
            f"<url><loc>https://mcp.so/servers/s{i:03d}</loc></url>" for i in range(100)) + "</urlset>")
        first = sync.fetch_sitemap_servers("mcpso", sync.MCPSO_SITEMAP_URL, http=_fake_text_ok(many))
        second = sync.fetch_sitemap_servers("mcpso", sync.MCPSO_SITEMAP_URL, http=_fake_text_ok(many))
        self.assertEqual([r["url"] for r in first["records"]], [r["url"] for r in second["records"]])

    def test_parse_error_is_unavailable(self):
        res = sync.fetch_sitemap_servers("mcpso", sync.MCPSO_SITEMAP_URL, http=_fake_text_ok("<not xml"))
        self.assertEqual(res["status"], "unavailable")
        self.assertIn("XML parse error", res["detail"])

    def test_network_failure_is_honest(self):
        res = sync.fetch_sitemap_servers("mcpso", sync.MCPSO_SITEMAP_URL, http=_fake_http_fail())
        self.assertEqual(res["status"], "unavailable")

    def test_sitemap_without_server_pages_is_unavailable(self):
        res = sync.fetch_sitemap_servers("mcpso", sync.MCPSO_SITEMAP_URL,
                                         http=_fake_text_ok("<urlset><url><loc>https://mcp.so/</loc></url></urlset>"))
        self.assertEqual(res["status"], "unavailable")


class TestSourceList(unittest.TestCase):
    """The researched source list: what works is wired, what cannot work is out."""

    def test_source_ids(self):
        self.assertEqual([s["id"] for s in sync.SOURCES],
                         ["modelcontextprotocol-reference", "mcp-registry-official", "mcpso"])

    def test_unusable_registries_are_not_scanned(self):
        # smithery and glama have no public machine endpoint (docs/MCP-INDEX.md
        # carries the measurements) — the list must not promise unreachable scans.
        ids = [s["id"] for s in sync.SOURCES]
        self.assertNotIn("smithery", ids)
        self.assertNotIn("glama", ids)

    def test_every_source_reports_honestly_when_it_fails(self):
        zone = _base_zone()
        result = sync.run_sync(zone, sources=[{"id": "x", "fetch": lambda http=None: {"status": "unavailable", "detail": "down"}}])
        self.assertEqual(result["reports"][0]["status"], "unavailable")
        self.assertEqual(result["change"]["added"], [])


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

    def test_verification_upgrade_flips_status_and_keeps_identity(self):
        """The unverified -> verified flip, on a record that is actually unverified.

        The dedupe test above seeds its record as already verified, so the flip
        branch never ran there; this is the regression test for it (review
        finding on #75).
        """
        zone = _base_zone()
        existing = zone["records"][0]  # filesystem-mcp
        existing["status"] = "unverified"  # the branch's precondition
        existing["capability"] = "my own wording"  # user-authored fields
        existing["keywords"] = ["mine"]
        fetched = {"status": "ok", "records": [
            {"id": "registry-official-mcp-registry-filesystem", "capability": "Filesystem (official registry)",
             "aliases": ["filesystem"], "summary": "s", "keywords": ["filesystem"],
             "kind": "external", "url": "https://github.com/modelcontextprotocol/servers/tree/main/src/filesystem",
             "source": "official MCP registry listing JSON (fetched 2026-12-31; published entry)",
             "verified_at": "2026-12-31", "status": "verified", "ttl_days": 30},
        ]}
        change = sync.refresh(zone["records"], [fetched])
        self.assertEqual(change["added"], [])  # no new record: the URL already existed
        self.assertEqual(change["updated"], ["filesystem-mcp"])  # the old id is reported
        rec = next(r for r in zone["records"] if r["id"] == "filesystem-mcp")
        self.assertEqual(rec["status"], "verified")  # the flip
        self.assertEqual(rec["verified_at"], "2026-12-31")
        self.assertIn("official MCP registry", rec["source"])
        self.assertEqual(rec["id"], "filesystem-mcp")  # the id survives — no rename
        self.assertEqual(rec["capability"], "my own wording")  # user-authored fields survive
        self.assertEqual(rec["keywords"], ["mine"])
        self.assertEqual(len(zone["records"]), 2)  # nothing added, nothing dropped

    def test_unverified_listing_does_not_flip_an_unverified_record(self):
        zone = _base_zone()
        zone["records"][0]["status"] = "unverified"
        fetched = {"status": "ok", "records": [
            {"id": "registry-mcpso-filesystem", "capability": "filesystem (listed on mcpso)",
             "aliases": ["filesystem"], "summary": "s", "keywords": ["filesystem"],
             "kind": "external", "url": "https://github.com/modelcontextprotocol/servers/tree/main/src/filesystem",
             "source": "mcpso sitemap listing (fetched 2026-12-31; existence evidence only)",
             "verified_at": "2026-12-31", "status": "unverified", "ttl_days": 30},
        ]}
        sync.refresh(zone["records"], [fetched])
        rec = next(r for r in zone["records"] if r["id"] == "filesystem-mcp")
        self.assertEqual(rec["status"], "unverified")  # a listing proves existence, not quality

    def test_verified_confirmation_wins_over_an_unverified_one_on_the_same_url(self):
        """Two sources naming one URL: the verified one must not be shadowed.

        Without this, mcp.so's unverified listing (last in SOURCES) would win
        the slot and skip the upgrade (review nit on #75).
        """
        zone = _base_zone()
        zone["records"][0]["status"] = "unverified"
        url = "https://github.com/modelcontextprotocol/servers/tree/main/src/filesystem"
        verified = {"id": "registry-official-mcp-registry-filesystem", "capability": "Filesystem (official registry)",
                    "aliases": ["filesystem"], "summary": "s", "keywords": ["filesystem"],
                    "kind": "external", "url": url,
                    "source": "official MCP registry listing JSON (fetched 2026-12-31; published entry)",
                    "verified_at": "2026-12-31", "status": "verified", "ttl_days": 30}
        unverified = {"id": "registry-mcpso-filesystem", "capability": "filesystem (listed on mcpso)",
                      "aliases": ["filesystem"], "summary": "s", "keywords": ["filesystem"],
                      "kind": "external", "url": url,
                      "source": "mcpso sitemap listing (fetched 2026-12-31; existence evidence only)",
                      "verified_at": "2026-12-31", "status": "unverified", "ttl_days": 30}
        change = sync.refresh(zone["records"], [
            {"status": "ok", "records": [verified]},
            {"status": "ok", "records": [unverified]},  # arrives last, as in SOURCES
        ])
        rec = next(r for r in zone["records"] if r["id"] == "filesystem-mcp")
        self.assertEqual(rec["status"], "verified")  # the upgrade still happens
        self.assertIn("official MCP registry", rec["source"])
        self.assertEqual(change["added"], [])
        self.assertEqual(change["updated"], ["filesystem-mcp"])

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
