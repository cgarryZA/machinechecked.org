"""The statements of a listed paper, for its page in the reader.

For a paper with a public PDF, MachineChecked's PDF reader finds the numbered statements by
their bold headings (`prooflens.pdfclaims`: the positions are approximate, and a statement in
unusual type can be missed). Each listed repository's `formalization.yaml`, read at its pinned
commit, says which statements it maps to Lean declarations (`prooflens.paper`, which also writes the page's data
and its statuses). Nothing here runs Lean or anything from a repository, and no statement's text is kept:
only its number, heading title and place on the page. An audit, when one is published, is what
says what Lean establishes.

The results are cached by PDF address and repository commits, so a build fetches only what is
new.
"""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

UA = {"User-Agent": "machinechecked.org (paper pages; https://machinechecked.org)"}


def pdf_address(paper: dict, version: str | None = None) -> str | None:
    """Where the build fetches the PDF: arXiv's address for automated access (of `version`, such
    as `v1`, when given), else the link."""
    links = paper.get("links", {})
    if paper["id"].startswith("arxiv:"):
        return "https://export.arxiv.org/pdf/" + paper["id"].split(":", 1)[1] + (version or "")
    return links.get("pdf")


# A transient failure (rate limiting, a server error, a dropped or timed-out connection) is
# retried after these waits, in seconds: about a minute in all. A host that says when to come
# back (`Retry-After`, in seconds or as a date) is waited for instead, up to RETRY_AFTER_MAX;
# one that asks for longer is not retried.
RETRY_WAITS = (2, 4, 8, 16, 32)
RETRY_AFTER_MAX = 120
# The pace of requests to one host: at most HOST_IN_FLIGHT at once, starting at least HOST_GAP
# seconds apart. An audit is hundreds of files on one host, read by several threads.
HOST_IN_FLIGHT = 4
HOST_GAP = 0.1
# What a build asked of each host (`prepare.py` reports it).
REQUESTS: dict[str, int] = {}

_sleep, _clock = time.sleep, time.monotonic


def _transient(e: OSError) -> bool:
    """A failure worth retrying: rate limiting, a server error, a dropped or timed-out
    connection. A host answering a burst of requests (an audit's hundreds of files) with 429 or
    503 is the common case."""
    if isinstance(e, urllib.error.HTTPError):
        return e.code == 429 or e.code >= 500
    return True


def refused_for_now(e: BaseException) -> bool:
    """Whether a read failed because the host was busy or broken for now (rate limiting, a server
    error, a timeout), rather than because what was asked for is not there."""
    import socket
    if isinstance(e, urllib.error.HTTPError):
        return e.code == 429 or e.code >= 500
    if isinstance(e, urllib.error.URLError):
        return isinstance(e.reason, (TimeoutError, socket.timeout))
    return isinstance(e, (TimeoutError, socket.timeout))


def retry_after(e: OSError) -> float | None:
    """The wait a refusal asks for (`Retry-After`, seconds or an HTTP date), in seconds; None
    when it names none."""
    import email.utils
    value = e.headers.get("Retry-After") if isinstance(e, urllib.error.HTTPError) and e.headers \
        else None
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    import datetime as _dt
    if when.tzinfo is None:
        when = when.replace(tzinfo=_dt.timezone.utc)
    return max(0.0, (when - _dt.datetime.now(_dt.timezone.utc)).total_seconds())


class _Host:
    """The pace of requests to one host: a bounded number at once, spaced, and held back as a
    whole while the host has asked to be left alone."""

    def __init__(self):
        import threading
        self.slots = threading.BoundedSemaphore(HOST_IN_FLIGHT)
        self.lock = threading.Lock()
        self.next = 0.0

    def wait_turn(self):
        with self.lock:
            now = _clock()
            start = max(now, self.next)
            self.next = start + HOST_GAP
        if start > now:
            _sleep(start - now)

    def hold(self, seconds: float):
        with self.lock:
            self.next = max(self.next, _clock() + seconds)


_hosts: dict[str, _Host] = {}


def _host(url: str) -> _Host:
    from urllib.parse import urlsplit
    name = urlsplit(url).netloc.lower()
    REQUESTS[name] = REQUESTS.get(name, 0) + 1
    if name not in _hosts:
        _hosts[name] = _Host()
    return _hosts[name]


def fetch(url: str, limit: int = 100_000_000, headers: dict | None = None) -> bytes:
    """The bytes at `url`, at most `limit` of them; the site's one way of reading the network
    (besides discovery). Requests to one host are paced; a transient failure is retried, as
    long as a refusal's `Retry-After` asks (up to RETRY_AFTER_MAX), else after RETRY_WAITS.
    Raises OSError when it cannot, ValueError when the answer is too large."""
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    host = _host(url)
    for attempt in range(len(RETRY_WAITS) + 1):
        try:
            with host.slots:
                host.wait_turn()
                with urllib.request.urlopen(req, timeout=120) as r:
                    data = r.read(limit + 1)
            break
        except OSError as e:
            if attempt == len(RETRY_WAITS) or not _transient(e):
                raise
            asked = retry_after(e)
            if asked is not None and asked > RETRY_AFTER_MAX:
                raise
            wait = asked if asked is not None else RETRY_WAITS[attempt]
            # The whole host waits, not only this request: its other files would be refused too.
            host.hold(wait)
            _sleep(wait)
    if len(data) > limit:
        raise ValueError(f"{url}: larger than {limit} bytes")
    return data


def stars(repo: str) -> int | None:
    """The repository's GitHub star count, or None when GitHub does not say (the site then keeps
    the registry's order of the paper's audits). Uses `GITHUB_TOKEN` when it is set; GitHub
    answers without one, with a lower rate limit."""
    import os
    token = os.environ.get("GITHUB_TOKEN")
    try:
        d = json.loads(fetch(f"https://api.github.com/repos/{repo}", 1_000_000,
                             {"Accept": "application/vnd.github+json",
                              **({"Authorization": f"Bearer {token}"} if token else {})}))
    except (OSError, ValueError):
        return None
    n = d.get("stargazers_count") if isinstance(d, dict) else None
    return n if type(n) is int and n >= 0 else None


def alignment(repo: str, commit: str) -> dict | None:
    """The repository's formalization.yaml at the commit, parsed, or None."""
    import yaml
    try:
        text = fetch(f"https://raw.githubusercontent.com/{repo}/{commit}/formalization.yaml",
                     2_000_000).decode("utf-8", "replace")
        fy = yaml.safe_load(text)
    except (OSError, ValueError, yaml.YAMLError):
        return None
    return fy if isinstance(fy, dict) else None


def view_pdf(paper: dict, version: str | None = None) -> str | None:
    """The PDF the reader shows: the paper's own PDF link, else arXiv's (of `version`, such as
    `v1`, when given)."""
    links = paper.get("links", {})
    if version is None and (links.get("pdf") or "").startswith("https://"):
        return links["pdf"]
    if (links.get("arxiv") or "").startswith("https://arxiv.org/abs/"):
        pdf = links["arxiv"].replace("/abs/", "/pdf/", 1)
        return re.sub(r"v[0-9]+$", "", pdf) + (version or "")
    return None


def claims_for(paper: dict, cache: Path, log=print, version: str | None = None) -> dict | None:
    """The paper's statements, with each repository's declared links (`prooflens.paper.
    paper_claims`), its page size and its PDF's digest; None when it has no PDF address, and
    `{"state": "unreadable", "detail": …}` when its PDF could not be read. With `version` (an
    arXiv version number such as `v1`), the statements of that version's PDF."""
    import subprocess
    from prooflens.paper import paper_claims
    from prooflens.pdfclaims import claims_from_pdf

    url = pdf_address(paper, version)
    if not url:
        return None
    fs = paper.get("formalisations", [])
    # Keyed also by MachineChecked's version: a newer one may find more in the same PDF.
    from importlib.metadata import version
    key = hashlib.sha256(json.dumps(["pdf-digest-v1", version("machinechecked"), url,
                                     [(f["repository"], f["commit"]) for f in fs]],
                                    sort_keys=True).encode()).hexdigest()[:20]
    hit = cache / f"{key}.json"
    if hit.exists():
        return json.loads(hit.read_text())
    try:
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "paper.pdf"
            data = fetch(url)
            if not data.startswith(b"%PDF"):
                raise ValueError("not a PDF")
            pdf.write_bytes(data)
            anchors, size = claims_from_pdf(pdf)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        log(f"{paper['id']}: PDF not read ({e})")
        return {"state": "unreadable", "detail": str(e)}
    claims = paper_claims(anchors, paper["title"],
                          [(f, alignment(f["repository"], f["commit"])) for f in fs])
    out = {"claims": claims, "page_size": list(size) if size else None,
           "pdf_sha256": hashlib.sha256(data).hexdigest()}
    hit.write_text(json.dumps(out))
    log(f"{paper['id']}: {len(claims)} statements, "
        f"{sum(1 for c in claims if c['links'])} linked by formalization.yaml")
    return out


def audits_for(paper: dict, log=print) -> dict:
    """Complete public snapshots, or a visible import state, of every registered audit. A
    repository's first audit is under the repository's name; a further one, such as an audit of
    another version of the paper, under `<repository>@<n>` (n = 2, 3, …). Each record names its
    `repository`, the version its listing names (`listing_version`, or None) and, when its
    descriptor was read, the publication it was read at (`publication`, see
    `follow.publication`): the first descriptor read, which is the one a loaded audit was
    checked against. A loaded audit whose index has a semantic summary also has it (`semantic`,
    see `summary.read`), read from the index that load checked; one whose descriptor lists a map
    of the formalisation has it (`map`, see `atlasmap.read`), checked against that audit."""
    import atlasmap
    import follow
    import summary
    from prooflens.paper import load_published_audit
    out = {}
    for f in paper.get("formalisations", []):
        for n, a in enumerate(f.get("audits", []), 1):
            key = f["repository"] if n == 1 else f"{f['repository']}@{n}"
            # A listing that names its audit's version supersedes the formalisation's
            # `paper_version`, which names one version for all its audits.
            project = {k: v for k, v in f.items() if k != "paper_version"} if a.get("version") \
                else f
            descriptor = a["url"].rstrip("/") + "/audit.json"
            seen = {}

            def reading(url, limit, descriptor=descriptor, seen=seen, audit=a["url"]):
                raw = fetch(url, limit)
                if url == descriptor and "descriptor" not in seen:
                    seen["descriptor"] = raw
                    seen["index_url"] = summary.index_url(audit, raw)
                elif url == seen.get("index_url"):
                    seen.setdefault("index", raw)
                return raw
            try:
                rec = load_published_audit(paper, project, a, reading)
            except (OSError, ValueError, KeyError, TypeError) as e:
                state = "unavailable" if isinstance(e, OSError) else "incompatible"
                rec = {"state": state, "detail": str(e), "url": a["url"]}
                # Refused for now (rate limited, a server error, a timeout): `prepare.keep`
                # keeps listing an audit the previous build read.
                if refused_for_now(e):
                    rec["refused"] = True
                log(f"{paper['id']}: audit {state}: {e}")
            # The summary never changes whether its audit loaded.
            semantic = summary.read(seen.get("index"), rec, f["repository"],
                                    seen.get("index_url")) if rec["state"] == "loaded" else None
            if semantic:
                rec["semantic"] = semantic
                if semantic["state"] != "loaded":
                    log(f"{paper['id']}: semantic summary {semantic['state']}: "
                        f"{semantic['detail']}")
            # Nor does the map.
            mapped = atlasmap.read(seen.get("descriptor"), seen.get("index"), rec,
                                   f["repository"], fetch) if rec["state"] == "loaded" else None
            if mapped:
                rec["map"] = mapped
                if mapped["state"] != "loaded":
                    log(f"{paper['id']}: map {mapped['state']}: {mapped['detail']}")
            try:
                published = follow.publication(json.loads(seen["descriptor"]))
            except (KeyError, ValueError):
                published = None
            out[key] = {**rec, "repository": f["repository"], "listing_version": a.get("version"),
                        **({"publication": published} if published else {})}
    return out
