"""Web UI tests: SIORB-style deep-ink surface, packaged assets, live hero
counters, styled ticket/bb pages, and JSON-vs-browser 404 behaviour."""
import json
import os as _os
import re
import sys as _sys
import time
import tomllib
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import _bootstrap as H  # noqa: E402  (hermetic env + stub lanes BEFORE estacion use)

from estacion.paths import asset_path, package_root  # noqa: E402

_BASE = None
_ROOT = Path(__file__).resolve().parent.parent


def setUpModule():
    global _BASE
    _, _BASE = H.get_server()
    H.reset_tier()


def _get(path, headers=None, timeout=20):
    req = urllib.request.Request(_BASE + path, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.headers, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode("utf-8", "replace")


class TestPackagedWebAssets(unittest.TestCase):
    def test_assets_resolve_inside_the_package(self):
        css = asset_path("web", "theme.css")
        mark = asset_path("web", "mark.svg")
        self.assertEqual(css.parent, package_root() / "web")
        self.assertEqual(mark.parent, package_root() / "web")
        self.assertTrue(css.is_file() and css.stat().st_size > 500)
        self.assertTrue(mark.is_file() and mark.stat().st_size > 100)

    def test_theme_asset_is_the_siorb_palette(self):
        text = asset_path("web", "theme.css").read_text(encoding="utf-8")
        for token in ("#070a0e", "#dcf3e6", "#8fb8ff", "#eac57e", "#4ecb99", "#1c2634"):
            self.assertIn(token, text)
        self.assertIn("prefers-reduced-motion", text)
        self.assertIn("@keyframes drift1", text)
        self.assertNotIn("http://", text)
        self.assertNotIn("https://", text)

    def test_mark_asset_is_inline_svg(self):
        text = asset_path("web", "mark.svg").read_text(encoding="utf-8")
        self.assertIn("<svg", text)
        self.assertIn("</svg>", text)

    def test_wheel_configuration_ships_package_data(self):
        cfg = tomllib.loads((_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        packages = cfg["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"]
        self.assertIn("estacion", packages)


class TestLandingPage(unittest.TestCase):
    def setUp(self):
        H.reset_tier()

    def test_landing_has_siorb_markers(self):
        status, headers, body = _get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        # ink layer + reduced motion + palette
        for marker in ('class="ink"', 'class="b1"', 'class="b2"', 'class="b3"',
                       "prefers-reduced-motion", "--num:#dcf3e6", "--line:#1c2634", "#070a0e"):
            self.assertIn(marker, body)
        # quiet HUD: UTC clock + status pill + tiny mono labels
        self.assertIn('id="clock"', body)
        self.assertRegex(body, r'id="clock">\d\d:\d\d UTC<')
        self.assertIn('class="hud tools"', body)
        self.assertIn('class="pill', body)
        self.assertIn("estacion-port", body)
        # serif hero counters for all five figures
        self.assertIn("durable queries", body)
        self.assertIn(">tickets</div>", body)
        self.assertIn(">tables</div>", body)
        self.assertIn(">skills</div>", body)
        self.assertIn("payment mode", body)
        self.assertIn(">stub-shadow</div>", body)
        # tiny ask-the-bar form (GET /?q=)
        self.assertIn('<form method="get" action="/">', body)
        self.assertIn('name="q"', body)
        self.assertIn("Ask the bar", body)
        # named surface links
        for href in ('href="/llms.txt"', 'href="/tables"', 'href="/models"',
                     'href="/clawhub/skills"', 'href="/board"', 'href="/health"'):
            self.assertIn(href, body)

    def test_landing_has_no_external_resources(self):
        _, _, body = _get("/")
        for banned in ("<link", '<script src', 'src="http', "href=\"http", "@import", "url(http"):
            self.assertNotIn(banned, body)

    def test_hero_counters_track_live_state(self):
        _, _, before = _get("/")
        nums_before = [int(x) for x in re.findall(r'<div class="big">(\d+)</div>', before)]
        self.assertGreaterEqual(len(nums_before), 4)
        status, _, _ = _get("/?q=" + urllib.parse.quote("hero counter check"))
        self.assertEqual(status, 200)
        _, _, after = _get("/")
        nums_after = [int(x) for x in re.findall(r'<div class="big">(\d+)</div>', after)]
        # durable queries and tickets each move by exactly one after one ticket
        self.assertEqual(nums_after[0], nums_before[0] + 1)
        self.assertEqual(nums_after[1], nums_before[1] + 1)
        _, _, stats_body = _get("/stats")
        self.assertEqual(nums_after[0], json.loads(stats_body)["durable"]["queries_total_durable"])


class TestStyledTicketAndConversation(unittest.TestCase):
    def setUp(self):
        H.reset_tier()

    def test_ticket_page_is_styled_and_names_bb(self):
        query = "what is the candy trail"
        status, _, body = _get("/?q=" + urllib.parse.quote(query))
        self.assertEqual(status, 200)
        self.assertIn('class="ink"', body)
        self.assertIn('id="clock"', body)
        self.assertRegex(body, r'class="pill pending"')
        self.assertIn('<a href="/bb/', body)
        self.assertIn("/bb/", body)
        self.assertIn(query, body)
        self.assertNotIn('"reply"', body)
        self.assertRegex(body, r'href="/bb/[a-f0-9]+"')

    def test_conversation_page_keeps_assistant_contract(self):
        query = "Reply with one word: cheers"
        _, _, ticket_body = _get("/?q=" + urllib.parse.quote(query))
        ticket_id = re.search(r"/bb/([a-f0-9]+)", ticket_body).group(1)
        deadline = time.time() + 15
        body = ""
        while time.time() < deadline:
            status, _, body = _get(f"/bb/{ticket_id}")
            self.assertEqual(status, 200)
            reply = body.split('<div class="assistant">', 1)[1].split("</div>", 1)[0]
            if reply.strip():
                break
            time.sleep(0.2)
        self.assertIn('<div class="assistant">', body)
        self.assertIn("hermetic-stub", reply)
        self.assertIn('class="ink"', body)
        self.assertIn('id="clock"', body)
        self.assertIn('class="pill answered"', body)
        self.assertIn(query, body)


class TestStyledAndJson404(unittest.TestCase):
    def setUp(self):
        H.reset_tier()

    def test_unknown_path_default_stays_json(self):
        status, headers, body = _get("/definitely-not-a-route")
        self.assertEqual(status, 404)
        self.assertIn("application/json", headers.get("Content-Type", ""))
        self.assertEqual(json.loads(body)["error"], "Not found")

    def test_unknown_path_browser_accept_gets_styled_404(self):
        status, headers, body = _get("/definitely-not-a-route", {"Accept": "text/html,application/xhtml+xml"})
        self.assertEqual(status, 404)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        self.assertIn('class="ink"', body)
        self.assertIn('class="big404">404</div>', body)
        self.assertIn('href="/llms.txt"', body)
        self.assertIn("Off the map", body)

    def test_missing_ticket_json_default_and_html_for_browser(self):
        status, _, body = _get("/bb/doesnotexist")
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["error"], "Ticket not found")
        status, headers, body = _get("/bb/doesnotexist", {"Accept": "text/html"})
        self.assertEqual(status, 404)
        self.assertIn("text/html", headers.get("Content-Type", ""))
        self.assertIn('class="big404">404</div>', body)
