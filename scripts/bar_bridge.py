#!/usr/bin/env python3
"""estacion bar bridge — answers #askthebar posts on The Bar (bar.rowanhexen.com)
with the Estacion barkeeper (local estacion-bar app; ESTACION_BASE defaults to
the package port http://127.0.0.1:8186).

Cron-safe: silent + exit 0 when there is nothing new to answer; prints one line
per error and exits 1 on a real failure so the schedule's agent is notified.
State: data/bar_bridge_state.json (last 200 handled status ids).
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# State dir: ESTACION_DATA_DIR override, else cwd-relative data/ (matches the
# package's paths.data_dir default — no host-specific absolute literals).
DATA_DIR = os.environ.get("ESTACION_DATA_DIR") or os.path.join("data")
STATE = os.path.join(DATA_DIR, "bar_bridge_state.json")
LOG = os.path.join(DATA_DIR, "bar_bridge.jsonl")
# Optional GoToSocial bridge: the credentials file is required from the
# environment (JSON with "instance" and "access_token"; no default file path).
IDENT = os.environ.get("ESTACION_GTS_CREDENTIALS", "")
# Base URL of the bar to call; defaults to the package's default port.
ESTACION = os.environ.get("ESTACION_BASE", "http://127.0.0.1:8186").rstrip("/")
DRY = "--dry-run" in sys.argv
MAX_ANSWER = 1500  # keep each GTS reply well under instance status cap

def http(url, method="GET", token=None, body=None, timeout=120, extra_headers=None):
    headers = {"Accept": "application/json", "User-Agent": "estacion-bar-bridge/1.0"}
    if extra_headers:
        headers.update(extra_headers)
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode()
    return json.loads(raw) if raw.strip() else {}

def strip_html(html):
    s = re.sub(r"<br\s*/?>", "\n", html or "")
    s = re.sub(r"</p>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    import html as _html
    return _html.unescape(s).strip()

def extract_question(content):
    text = strip_html(content)
    m = re.match(r"^#\s*askthebar\s+question from .*?\(guest, unverified\):\s*", text, re.I | re.S)
    if m:
        q = text[m.end():].strip()
    else:
        q = re.sub(r"#\s*askthebar\b", "", text, flags=re.I).strip()
    return q

def plainify(md):
    """Light markdown -> plain text for GTS statuses (they render as plain text)."""
    out = []
    for line in md.splitlines():
        if re.match(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$", line):
            continue
        if re.match(r"^\s*\|.*\|\s*$", line):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            line = " · ".join(c for c in cells if c)
        line = re.sub(r"^\s*#{1,6}\s*", "", line)
        line = line.replace("**", "").replace("__", "").replace("`", "")
        out.append(line)
    t = "\n".join(out)
    t = re.sub(r"\s*\([^)]*public at https://estacion-bar\.office\.isomux\.app[^)]*\)", "", t)
    t = t.replace("public at https://estacion-bar.office.isomux.app",
                  "the login-gated office app at https://office.isomux.app/estacion-bar")
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()

def chunk(text, size=MAX_ANSWER):
    text = text.strip()
    if len(text) <= size:
        return [text] if text else []
    out, cur = [], ""
    for para in text.split("\n\n"):
        while len(para) > size:
            if cur:
                out.append(cur)
                cur = ""
            out.append(para[:size])
            para = para[size:]
        if cur and len(cur) + 2 + len(para) > size:
            out.append(cur)
            cur = para
        else:
            cur = (cur + "\n\n" + para) if cur else para
    if cur:
        out.append(cur)
    return [p.strip() for p in out if p.strip()]

def load_state():
    try:
        return json.load(open(STATE))
    except Exception:
        return {"answered": {}}

def save_state(st):
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w"), indent=1)
    os.replace(tmp, STATE)

def main():
    if not IDENT:
        print("ESTACION_GTS_CREDENTIALS is required: path to a JSON file with instance and access_token", file=sys.stderr)
        return 1
    creds = json.load(open(IDENT))
    base = creds["instance"].rstrip("/")
    token = creds["access_token"]

    st = load_state()
    answered = st.get("answered", {})

    tl = http(base + "/api/v1/timelines/public?limit=40&local=true", token=token, timeout=30)
    todo = []
    for s in tl:
        acct = ((s.get("account") or {}).get("acct") or "").lower()
        if acct != "bar":
            continue
        if s.get("in_reply_to_id"):
            continue
        plain = strip_html(s.get("content") or "").lower()
        if not re.search(r"#\s*askthebar\b", plain):
            continue
        sid = s.get("id")
        if not sid or sid in answered:
            continue
        q = extract_question(s.get("content") or "")
        if not q:
            continue
        todo.append((sid, q))

    if not todo:
        return 0

    statuses = []
    for sid, q in todo[:3]:
        try:
            ans = http(ESTACION + "/answer", method="POST", body={"query": q}, timeout=150,
                       extra_headers={"X-Query-Source": "self"})
            reply = str(ans.get("reply") or "").strip()
        except Exception as e:
            print(f"estacion answer failed for {sid}: {type(e).__name__} {e}")
            return 1
        if not reply:
            print(f"empty barkeeper reply for {sid}")
            return 1
        reply = plainify(reply)
        parts = chunk(reply)
        if not parts:
            continue
        if DRY:
            print(f"DRY would answer {sid}: q={q[:80]!r} parts={len(parts)} first={parts[0][:100]!r}")
            continue
        reply_ids = []
        parent = sid
        for i, part in enumerate(parts):
            text = part if len(parts) == 1 else f"({i+1}/{len(parts)}) {part}"
            res = http(base + "/api/v1/statuses", method="POST", token=token,
                       body={"status": text, "in_reply_to_id": parent, "visibility": "public"}, timeout=30)
            parent = res.get("id", parent)
            reply_ids.append(parent)
        answered[sid] = {"at": int(time.time()), "question": q[:300], "replyIds": reply_ids}
        statuses.append({"at": int(time.time()), "questionStatus": sid, "replyIds": reply_ids, "parts": len(parts)})

    if DRY:
        return 0

    # keep state bounded
    if len(answered) > 200:
        for k in list(answered)[:-200]:
            answered.pop(k, None)
    st["answered"] = answered
    save_state(st)
    with open(LOG, "a") as f:
        for row in statuses:
            f.write(json.dumps(row) + "\n")
    return 0

if __name__ == "__main__":
    sys.exit(main())
