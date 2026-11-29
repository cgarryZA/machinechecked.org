"""A host that refuses for now (#79): `claims.fetch` waits as a 429's `Retry-After` asks, up to
a cap, backs off for about a minute otherwise, and paces its requests to one host; an audit the
previous build read and whose host refuses now is kept listed, saying when it was last read,
with nothing of it shown.

A local server serves the synthetic toy audit (`fixtures/paper-audit/toy/`) and refuses as each
test says; the audit's https address is read from it."""

import json
import sys
import threading
import time
import urllib.error
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import build  # noqa: E402
import claims  # noqa: E402
import papers  # noqa: E402
import prepare  # noqa: E402
from test_paper_audits import AUDIT, AUDIT_URL, REPO  # noqa: E402
from test_snapshot import no_network, reader, registry  # noqa: E402


class Server:
    """Serves `fixtures/paper-audit/toy/` at `/toy/` and `previous` at `/build.json`; refuses
    with 429 and `retry_after` while `refuse(path)` says so. Counts requests and the most in
    flight at once."""

    def __init__(self):
        self.refuse = lambda path: False
        self.retry_after = None
        self.previous = None
        self.requests, self.in_flight, self.most = [], 0, 0
        self.lock = threading.Lock()
        srv = self

        class Handler(SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                with srv.lock:
                    srv.requests.append(self.path)
                    srv.in_flight += 1
                    srv.most = max(srv.most, srv.in_flight)
                try:
                    time.sleep(0.01)
                    if srv.refuse(self.path):
                        self.send_response(429)
                        if srv.retry_after is not None:
                            self.send_header("Retry-After", srv.retry_after)
                        self.end_headers()
                        return
                    if self.path == "/build.json" and srv.previous is not None:
                        body = json.dumps(srv.previous).encode()
                    else:
                        f = AUDIT / self.path[len("/toy/"):] if self.path.startswith("/toy/") \
                            else None
                        if not f or not f.is_file():
                            self.send_response(404)
                            self.end_headers()
                            return
                        body = f.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                finally:
                    with srv.lock:
                        srv.in_flight -= 1

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


@pytest.fixture
def server(monkeypatch):
    s = Server()
    real = claims.fetch
    # The audit's https address, and the site's own, are read from the local server.
    monkeypatch.setattr(claims, "fetch", lambda url, *a, **k: real(
        url.replace(AUDIT_URL, s.base + "/toy/").replace(build.ORIGIN, s.base), *a, **k))
    monkeypatch.setattr(claims, "alignment", lambda repo, commit: None)
    monkeypatch.setattr(claims, "RETRY_WAITS", (0.05, 0.05, 0.05))
    monkeypatch.setattr(claims, "_hosts", {})
    yield s
    s.httpd.shutdown()


def paper():
    return {"id": "curated:toy-paper", "title": "A Toy Paper on Even and Triangular Numbers",
            "authors": ["A. Author"], "listing": "curated", "links": {},
            "formalisations": [{"repository": REPO, "commit": "9" * 40,
                                "stated_by": {"source": "curated"},
                                "audits": [{"url": AUDIT_URL, "author": "A. Author"}]}]}


# -- the fetch ----------------------------------------------------------------------------------

def test_a_429_with_retry_after_is_waited_for_and_clears(server):
    asked = {"n": 0}

    def refuse(path):
        asked["n"] += 1
        return asked["n"] <= 2
    server.refuse, server.retry_after = refuse, "1"
    start = time.monotonic()
    got = claims.fetch(AUDIT_URL + "audit.json", 1_000_000)
    waited = time.monotonic() - start
    assert json.loads(got)["schema"] == "machinechecked/audit@1"
    assert len(server.requests) == 3
    assert 2.0 <= waited < 5, waited  # two refusals, each asking for a second


def test_retry_after_as_a_date_is_honoured(server, monkeypatch):
    import email.utils
    asked = {"n": 0}

    def refuse(path):
        asked["n"] += 1
        return asked["n"] == 1
    server.refuse = refuse
    server.retry_after = email.utils.formatdate(time.time() + 2, usegmt=True)
    start = time.monotonic()
    claims.fetch(AUDIT_URL + "audit.json", 1_000_000)
    assert time.monotonic() - start >= 0.9


def test_a_refusal_that_never_clears_gives_up_after_the_retries(server):
    server.refuse, server.retry_after = (lambda path: True), "0"
    with pytest.raises(urllib.error.HTTPError) as e:
        claims.fetch(AUDIT_URL + "audit.json", 1_000_000)
    assert e.value.code == 429 and claims.refused_for_now(e.value)
    assert len(server.requests) == len(claims.RETRY_WAITS) + 1


def test_a_wait_longer_than_the_cap_is_not_taken(server):
    server.refuse, server.retry_after = (lambda path: True), str(claims.RETRY_AFTER_MAX + 1)
    start = time.monotonic()
    with pytest.raises(urllib.error.HTTPError):
        claims.fetch(AUDIT_URL + "audit.json", 1_000_000)
    assert len(server.requests) == 1 and time.monotonic() - start < 1


def test_the_real_backoff_covers_a_minute():
    assert sum(claims.RETRY_WAITS) >= 60 and claims.RETRY_AFTER_MAX >= 60


def test_an_audits_files_are_read_at_a_bounded_pace(server):
    got = claims.audits_for(paper(), log=lambda m: None)[REPO]
    assert got["state"] == "loaded"
    assert server.most <= claims.HOST_IN_FLIGHT
    assert claims.REQUESTS.get(server.base.split("//")[1], 0) >= len(server.requests)


# -- an audit its host refuses now --------------------------------------------------------------

def test_an_audit_refused_now_that_the_last_build_read_is_kept_listed(tmp_path, monkeypatch,
                                                                      server):
    # The previous build read it, at a recorded time.
    server.previous = {"papers": {"curated:toy-paper": [{"repository": REPO, "audits": [
        {"url": AUDIT_URL, "state": "loaded", "release": "r-29deb108a22e",
         "commit": "956fe0b95b0b16794dd7d0a52827ec9bd260f745",
         "read_at": "2026-11-29T18:25+00:00"}]}]}}
    server.refuse, server.retry_after = (lambda path: path.startswith("/toy/")), "0"
    snap = prepare.prepare(registry(tmp_path, paper()), tmp_path / "snapshot", None,
                           log=lambda m: None)
    a = snap["audits"]["curated:toy-paper"][REPO]
    assert a["state"] == "unavailable" and a["refused"]
    assert a["last_read"] == {"at": "2026-11-29T18:25+00:00", "release": "r-29deb108a22e",
                              "commit": "956fe0b95b0b16794dd7d0a52827ec9bd260f745"}
    assert a["detail"] == ("Could not be read in this build: its host answered HTTP Error 429: "
                           "Too Many Requests. It was last read at 2026-11-29 18:25 UTC, release "
                           "r-29deb108a22e; it is shown again when it is read again.")
    no_network(monkeypatch)
    build.build(tmp_path / "out", reader(tmp_path), tmp_path / "snapshot")
    page = (tmp_path / "out" / "papers" / "toy-paper" / "index.html").read_text()
    # The page keeps the audit and its link, says why, and shows nothing it did not read.
    assert f'href="{papers.reader_url(AUDIT_URL)}"' in page
    assert "Could not be read in this build" in page and "last read at 2026-11-29 18:25 UTC" in page
    assert "commit <code>956fe0b" not in page
    data = json.loads((tmp_path / "out" / "papers" / "toy-paper" / "data" / "index.json")
                      .read_text())
    assert not any(c.get("by_project") for c in data["claims"])
    built = json.loads((tmp_path / "out" / "build.json").read_text())
    [rec] = built["papers"]["curated:toy-paper"][0]["audits"]
    assert rec["state"] == "unavailable" and rec["last_read"]["at"] == "2026-11-29T18:25+00:00"
    # The next build that is refused again keeps the same last read.
    assert prepare.keep({"state": "unavailable", "refused": True, "url": AUDIT_URL,
                         "detail": "HTTP Error 503"},
                        {AUDIT_URL: rec})["last_read"] == rec["last_read"]


def test_an_audit_refused_now_that_no_build_read_says_only_why(tmp_path, server):
    server.previous = {"papers": {}}
    server.refuse, server.retry_after = (lambda path: path.startswith("/toy/")), "0"
    snap = prepare.prepare(registry(tmp_path, paper()), tmp_path / "snapshot", None,
                           log=lambda m: None)
    a = snap["audits"]["curated:toy-paper"][REPO]
    assert a["state"] == "unavailable" and "last_read" not in a
    assert a["detail"] == "HTTP Error 429: Too Many Requests"


def test_an_audit_gone_is_not_kept(tmp_path, server):
    """A 404 is not a refusal for now: the audit is reported as it is."""
    server.previous = {"papers": {"curated:toy-paper": [{"audits": [
        {"url": AUDIT_URL, "state": "loaded", "read_at": "2026-11-29T18:25+00:00"}]}]}}
    snap = prepare.prepare(registry(tmp_path, {**paper(), "formalisations": [{
        **paper()["formalisations"][0],
        "audits": [{"url": AUDIT_URL + "gone/", "author": "A. Author"}]}]}),
        tmp_path / "snapshot", None, log=lambda m: None)
    a = snap["audits"]["curated:toy-paper"][REPO]
    assert a["state"] == "unavailable" and "last_read" not in a and not a.get("refused")


def test_a_previous_build_without_read_times_says_so(server):
    rec = prepare.keep({"state": "unavailable", "refused": True, "url": AUDIT_URL,
                        "detail": "HTTP Error 429: Too Many Requests"},
                       {AUDIT_URL: {"state": "loaded", "release": "r-1", "commit": None,
                                    "read_at": None}})
    assert "last read by an earlier build of this site, at a time it did not record, " \
        "release r-1" in rec["detail"]


def test_a_loaded_audit_records_when_it_was_read(tmp_path, server):
    server.previous = {}
    snap = prepare.prepare(registry(tmp_path, paper()), tmp_path / "snapshot", None,
                           log=lambda m: None)
    a = snap["audits"]["curated:toy-paper"][REPO]
    assert a["state"] == "loaded" and a["read_at"].endswith("+00:00")
