"""scripts/bar_bridge.py — coverage-focused hermetic tests (added test/hermetic-suite):
extract_question / strip_html / plainify / chunk pure functions, the http() helper
against a mocked urlopen, and main() driven end-to-end with a fake GTS + fake bar."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _bootstrap as H  # noqa: E402,F401  (temp data dir before any import needs it)
import bar_bridge as bb  # noqa: E402  (scripts/ put on sys.path by _bootstrap)


class TestStripHtml(unittest.TestCase):
    def test_br_and_p_become_newlines(self):
        self.assertEqual(bb.strip_html("a<br>b</p>c"), "a\nb\nc")

    def test_tags_dropped_entities_unescaped(self):
        self.assertEqual(bb.strip_html("<p>Tom &amp; Bob <b>ok</b></p>"), "Tom & Bob ok")

    def test_none_empty(self):
        self.assertEqual(bb.strip_html(None), "")


class TestExtractQuestion(unittest.TestCase):
    def test_guest_prefix_stripped(self):
        c = "#askthebar question from Bob (guest, unverified): what is MAP-Elites?"
        self.assertEqual(bb.extract_question(c), "what is MAP-Elites?")

    def test_plain_hashtag(self):
        self.assertEqual(bb.extract_question("hey #askthebar how do I proxy?"), "hey  how do I proxy?")  # tag removal leaves the gap

    def test_case_and_spacing(self):
        c = "# AskTheBar question from Ada (guest, unverified):  deep links?"
        self.assertEqual(bb.extract_question(c), "deep links?")

    def test_no_hashtag_returns_text(self):
        self.assertEqual(bb.extract_question("random post"), "random post")


class TestPlainify(unittest.TestCase):
    def test_markdown_table_to_dots(self):
        md = "| lane | cost |\n|---|---|\n| free | 0 |\n"
        out = bb.plainify(md)
        self.assertEqual(out, "lane · cost\nfree · 0")

    def test_heading_bold_code_stripped(self):
        self.assertEqual(bb.plainify("## Title\n**bold** and `code`"), "Title\nbold and code")

    def test_office_link_rewritten(self):
        t = bb.plainify("see it public at https://estacion-bar.office.isomux.app now")
        self.assertNotIn("estacion-bar.office", t)
        self.assertIn("office.isomux.app/estacion-bar", t)

    def test_parenthetical_link_dropped(self):
        t = bb.plainify("answer (public at https://estacion-bar.office.isomux.app/#x)")
        self.assertEqual(t, "answer")

    def test_blank_runs_collapsed(self):
        self.assertEqual(bb.plainify("a\n\n\n\nb"), "a\n\nb")


class TestChunk(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(bb.chunk(""), [])

    def test_short_whole(self):
        self.assertEqual(bb.chunk("hello"), ["hello"])

    def test_paragraphs_accumulate_to_limit(self):
        parts = bb.chunk("x" * 100 + "\n\n" + "y" * 100, size=150)
        self.assertEqual(len(parts), 2)

    def test_oversized_paragraph_hard_split(self):
        t = "z" * 3200
        parts = bb.chunk(t)
        self.assertTrue(all(len(p) <= bb.MAX_ANSWER for p in parts))
        self.assertEqual("".join(parts), t)

    def test_no_empty_chunks(self):
        self.assertTrue(all(p.strip() for p in bb.chunk("a\n\n\n   \nb")))


class TestHttpHelper(unittest.TestCase):
    def _resp(self, payload):
        raw = json.dumps(payload).encode()
        cm = mock.MagicMock()
        cm.__enter__.return_value.read.return_value = raw
        return cm

    def test_get_json_and_headers(self):
        with mock.patch("urllib.request.urlopen", return_value=self._resp({"ok": 1})) as u:
            out = bb.http("https://x.test/api", token="TOK")
        self.assertEqual(out, {"ok": 1})
        req = u.call_args[0][0]
        self.assertEqual(req.headers["Authorization"], "Bearer TOK")
        self.assertEqual(req.get_method(), "GET")

    def test_post_body_and_content_type(self):
        with mock.patch("urllib.request.urlopen", return_value=self._resp({"id": "9"})) as u:
            out = bb.http("https://x.test/s", method="POST", body={"a": 1})
        self.assertEqual(out, {"id": "9"})
        req = u.call_args[0][0]
        self.assertEqual(req.get_method(), "POST")
        self.assertIn("application/json", req.headers["Content-type"] if "Content-type" in req.headers else req.headers["Content-Type"])

    def test_empty_body_returns_dict(self):
        cm = mock.MagicMock()
        cm.__enter__.return_value.read.return_value = b"  "
        with mock.patch("urllib.request.urlopen", return_value=cm):
            self.assertEqual(bb.http("https://x.test"), {})


def _creds(tmp):
    p = os.path.join(tmp, "creds.json")
    with open(p, "w") as f:
        json.dump({"instance": "https://gts.test", "access_token": "TOK"}, f)
    return p


def _post(sid, acct, content, reply_to=None):
    return {"id": sid, "account": {"acct": acct}, "content": content, "in_reply_to_id": reply_to}


class TestMainFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = H._TMP
        self.state = os.path.join(self.tmp, f"bb_state_{id(self)}.json")
        self.log = os.path.join(self.tmp, f"bb_log_{id(self)}.jsonl")
        self.p1 = mock.patch.object(bb, "STATE", self.state)
        self.p2 = mock.patch.object(bb, "LOG", self.log)
        self.p3 = mock.patch.object(bb, "IDENT", _creds(self.tmp))
        self.p4 = mock.patch.object(bb, "DRY", False)
        for p in (self.p1, self.p2, self.p3, self.p4):
            p.start()
            self.addCleanup(p.stop)

    def _run(self, timeline, answer_reply="long " * 600, estacion_error=None):
        calls = {"statuses": []}

        def fake_http(url, method="GET", token=None, body=None, timeout=30, extra_headers=None):
            if url.endswith("/timelines/public?limit=40&local=true"):
                return timeline
            if url.endswith("/api/v1/statuses"):
                n = str(len(calls["statuses"]) + 1)
                calls["statuses"].append(body)
                return {"id": n}
            if url.endswith("/answer"):
                if estacion_error:
                    raise estacion_error
                return {"reply": answer_reply}
            raise AssertionError(f"unexpected url {url}")

        with mock.patch.object(bb, "http", fake_http):
            rc = bb.main()
        return rc, calls

    def test_nothing_to_do_is_quiet_zero(self):
        rc, calls = self._run([_post("1", "someone", "no tag here")])
        self.assertEqual(rc, 0)
        self.assertEqual(calls["statuses"], [])
        self.assertFalse(os.path.exists(self.log))

    def test_filters_reply_other_acct_and_already_answered(self):
        posts = [
            _post("1", "bar", "#askthebar q1"),            # target
            _post("2", "bar", "#askthebar q2", reply_to="1"),  # a reply, skip
            _post("3", "alice", "#askthebar q3"),          # wrong acct, skip
            _post("1", "bar", "#askthebar q1"),            # dup id after answered, skip on 2nd run
        ]
        rc, calls = self._run(posts)
        self.assertEqual(rc, 0)
        self.assertTrue(calls["statuses"])
        first = json.load(open(self.state))
        self.assertEqual(list(first["answered"].keys()), ["1"])
        rc2, calls2 = self._run(posts)  # second sweep: already answered
        self.assertEqual(rc2, 0)
        self.assertEqual(calls2["statuses"], [])

    def test_long_answer_threaded_and_prefixed(self):
        rc, calls = self._run([_post("7", "bar", "#askthebar question from Bob (guest, unverified): big?")])
        self.assertEqual(rc, 0)
        self.assertGreater(len(calls["statuses"]), 1)
        self.assertEqual(calls["statuses"][0]["in_reply_to_id"], "7")
        self.assertTrue(calls["statuses"][1]["in_reply_to_id"] != "7")  # chains to prior reply id
        self.assertTrue(calls["statuses"][1]["status"].startswith("(2/"))
        self.assertEqual({s["visibility"] for s in calls["statuses"]}, {"public"})

    def test_estacion_failure_returns_one(self):
        rc, _ = self._run([_post("8", "bar", "#askthebar fail me")], estacion_error=RuntimeError("boom"))
        self.assertEqual(rc, 1)

    def test_empty_reply_returns_one(self):
        rc, _ = self._run([_post("9", "bar", "#askthebar empty")], answer_reply="   ")
        self.assertEqual(rc, 1)

    def test_dry_run_writes_nothing(self):
        with mock.patch.object(bb, "DRY", True):
            rc, calls = self._run([_post("10", "bar", "#askthebar dry?")])
        self.assertEqual(rc, 0)
        self.assertEqual(calls["statuses"], [])
        self.assertFalse(os.path.exists(self.state))

    def test_state_trimmed_to_last_200(self):
        st = {"answered": {str(i): {"at": i} for i in range(1, 206)}}
        json.dump(st, open(self.state, "w"))
        rc, _ = self._run([_post("206", "bar", "#askthebar trim?")])
        self.assertEqual(rc, 0)
        kept = json.load(open(self.state))["answered"]
        self.assertLessEqual(len(kept), 201)
        self.assertIn("206", kept)
        self.assertNotIn("1", kept)


class TestStateHelpers(unittest.TestCase):
    def test_load_state_corrupt_defaults(self):
        with mock.patch.object(bb, "STATE", os.path.join(H._TMP, "nope.json")):
            self.assertEqual(bb.load_state(), {"answered": {}})

    def test_save_atomic_roundtrip(self):
        p = os.path.join(H._TMP, "rt_state.json")
        with mock.patch.object(bb, "STATE", p):
            bb.save_state({"answered": {"a": 1}})
            self.assertEqual(bb.load_state()["answered"]["a"], 1)
        self.assertFalse(os.path.exists(p + ".tmp"))


if __name__ == "__main__":
    unittest.main()
