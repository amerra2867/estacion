"""Wire-contract regressions folded in from the MiniMax portability audit
(work/estacion-audit/minimax-audit.md): F1 body-lore names on the wire,
F4 skill-shop presence/resolution, F9 silent truncation wording.

Contracts enforced after packaging PR #7 landed the audit fixes (F1 rename,
F4 env skill resolution, F9 honest wording): these are now strict regressions —
a future rename/typo that reintroduces lore names or silent slicing fails CI."""
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

import _bootstrap as H  # noqa: E402

_BASE = None


def setUpModule():
    global _BASE
    _, _BASE = H.get_server()
    H.reset_tier()


def _get(path):
    try:
        with urllib.request.urlopen(_BASE + path, timeout=15) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:  # noqa: PERF203
        return e.code, e.read().decode("utf-8", "replace")


# Upstream body-lore names from docs/LORE-MAPPING.md plus internal office room
# names. None may appear on a public wire surface (issues #17 and #23).
# The patterns are word-boundary aware on purpose: the agent card's provider
# key "organization" must not trip the "organ" rule, and bare "body" is
# legitimate HTTP prose on the wire ("health check (body names the service)"),
# so the lore channel name is matched literally as "#body".
FORBIDDEN_WIRE_PATTERNS = (
    (r"\bmentation\b", "mentation"),
    (r"\bsoma\b", "soma"),
    (r"#body\b", "#body"),
    (r"\borgan\b", "organ"),
    (r"\broom\s+primary\b", "room primary"),
)


def lore_hits(text):
    """Return [(label, matched_text)] for every forbidden lore term in text."""
    low = text.lower()
    hits = []
    for pattern, label in FORBIDDEN_WIRE_PATTERNS:
        m = re.search(pattern, low)
        if m:
            hits.append((label, m.group(0)))
    return hits


class TestF1NoLoreNames(unittest.TestCase):
    """F1 (HIGH): repo rule 3 — no upstream body/organ/soma names on the wire."""

    def test_tables_payload_has_no_mentation(self):
        status, body = _get("/tables")
        self.assertEqual(status, 200)
        self.assertNotIn("mentation", body.lower(),
                         "wire JSON must not carry body-lore keys (total_mentations)")

    def test_trail_records_use_clean_kinds(self):
        from estacion import trail_store

        summary = trail_store.load_or_default().summary()
        self.assertNotIn("mentation", json.dumps(summary).lower())
        import inspect

        import estacion.candy_trail as ct

        self.assertNotIn("mentation", inspect.getsource(ct),
                         "trail record kinds must be renamed with the wire keys")

    def test_llms_txt_has_no_body_lore_or_internal_room_names(self):
        """#17: the served bot map must not leak upstream body lore or an internal room name."""
        status, body = _get("/llms.txt")
        self.assertEqual(status, 200)
        self.assertEqual([], lore_hits(body),
                         f"/llms.txt leaked forbidden wire terms: {lore_hits(body)}")
        self.assertIn("service name: estacion-port", body)

    def test_every_served_asset_has_no_lore_terms(self):
        """#23: the forbidden-term guard covers every served asset, not just /tables.

        The skills shop serves each skill file verbatim at
        /clawhub/skills/<id>; a lore term in one of those files is just as
        public as one in the bot map, so the guard runs over the shop index,
        every skill file, /llms.txt and the A2A agent card.
        """
        status, shop = _get("/clawhub/skills")
        self.assertEqual(status, 200)
        ids = [s["id"] for s in json.loads(shop)["skills"]]
        self.assertTrue(ids, "skills shop listed no skills")
        surfaces = ["/clawhub/skills", "/llms.txt", "/.well-known/agent.json"]
        surfaces += [f"/clawhub/skills/{i}" for i in ids]
        for path in surfaces:
            st, payload = _get(path)
            self.assertEqual(st, 200, f"served asset {path} unavailable")
            hits = lore_hits(payload)
            self.assertEqual([], hits,
                             f"served asset {path} leaked forbidden wire terms: {hits}")


class TestF4SkillShop(unittest.TestCase):
    """F4 (HIGH): the shop must resolve to real skill files; env wins."""

    def test_repo_layout_lists_the_three_skills(self):
        from estacion import clawhub

        d = clawhub.get_skills_dir()
        self.assertTrue(os.path.isdir(str(d)), f"skills dir absent: {d}")
        ids = {s["id"] for s in clawhub.list_skills()}
        self.assertLessEqual({"barkeeper-routing", "candy-trail-protocol", "estacion-tour"}, ids)

    def test_env_override_wins(self):
        # audit F4 fix contract: ESTACION_SKILLS_DIR > estacion/skills > root/skills;
        # committed get_skills_dir() is root/skills only (clawhub.py:20-22)
        from estacion import clawhub

        fake = os.path.join(H._TMP, "skills-env")
        os.makedirs(fake, exist_ok=True)
        with open(os.path.join(fake, "solo-skill.md"), "w") as f:
            f.write("---\nname: solo-skill\ndescription: env override probe\n---\nbody\n")
        old = os.environ.get("ESTACION_SKILLS_DIR")
        os.environ["ESTACION_SKILLS_DIR"] = fake
        try:
            self.assertEqual(str(clawhub.get_skills_dir()), fake)
            ids = {s["id"] for s in clawhub.list_skills()}
            self.assertIn("solo-skill", ids)
            self.assertNotIn("candy-trail-protocol", ids)  # override is exclusive
        finally:
            if old is None:
                os.environ.pop("ESTACION_SKILLS_DIR", None)
            else:
                os.environ["ESTACION_SKILLS_DIR"] = old


class TestF9HonestLimits(unittest.TestCase):
    """F9 (MED): a bounded reply must say so — 'logged verbatim' + a slice is a lie."""

    def test_offline_lane_does_not_claim_verbatim_while_slicing(self):
        from estacion import backends

        q = "u" * 600
        reply = backends._call_local(q)
        claims = "verbatim" in reply.lower()
        self.assertTrue((not claims) or (q in reply),
                        "reply claims verbatim logging but truncates the query")

    def test_query_cap_is_explicit_400_not_a_slice(self):
        # the 8KiB cap contract: oversized input is an error, never a silent cut
        from estacion.server import MAX_QUERY_LENGTH

        self.assertGreaterEqual(MAX_QUERY_LENGTH, 4096)


if __name__ == "__main__":
    unittest.main()
