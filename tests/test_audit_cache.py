"""What a build keeps of each audit (#81): a later build reads an audit's descriptor and index
afresh and takes its other files from what was kept while the audit's publication is the same,
so that it asks the audit's host for a handful of files, not hundreds; the site it renders is
the same as from a fresh read. A new publication is read in full; a kept copy that fails
MachineChecked's checks is dropped and read afresh; what a build did not use is removed.

The audit is the map fixture (`fixtures/map-audit/mapped/`), served from a copy at its address."""

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import build  # noqa: E402
import claims  # noqa: E402
import prepare  # noqa: E402
from test_snapshot import no_network, reader, registry, tree  # noqa: E402

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "map-audit" / "mapped"
URL = "https://audit.example/toy-map/mapped/"
PAPER = {"id": "curated:toy-map", "title": "A Toy Paper on Even and Triangular Numbers",
         "authors": ["A synthetic example"], "listing": "curated",
         "links": {"pdf": "https://paper.example/toy-map.pdf"},
         "formalisations": [{"repository": "example/toy-map", "commit": "9" * 40,
                             "stated_by": {"source": "curated"},
                             "audits": [{"url": URL, "author": "A. Author"}]}]}


@pytest.fixture
def host(tmp_path, monkeypatch):
    """The audit served from a copy (`root`), each request recorded (`asked`)."""
    root = tmp_path / "served"
    shutil.copytree(FIXTURE, root)
    asked = []

    def fetch(url, limit=100_000_000, headers=None):
        asked.append(url)
        if url.startswith(URL) and (root / url[len(URL):]).is_file():
            return (root / url[len(URL):]).read_bytes()
        raise OSError(f"offline: {url}")
    monkeypatch.setattr(claims, "fetch", fetch)
    monkeypatch.setattr(claims, "alignment", lambda repo, commit: None)
    monkeypatch.setattr(claims, "KEPT", {})
    return {"root": root, "asked": asked}


def run(tmp_path, name, cache, monkeypatch):
    """A build: prepare (with the audit cache `cache`) and render; the requests to the audit's
    host, the snapshot and the site's files."""
    snap = prepare.prepare(registry(tmp_path / name, PAPER), tmp_path / name / "snapshot", None,
                           log=lambda m: None, previous={}, audit_cache=cache)
    with monkeypatch.context() as m:
        no_network(m)
        build.build(tmp_path / name / "out", reader(tmp_path / name), tmp_path / name / "snapshot")
    return snap, tree(tmp_path / name / "out")


def without_read_times(files: dict) -> dict:
    """The site's files with the times of the reads (in `build.json`) left out: two builds read
    at different times."""
    out = dict(files)
    b = json.loads(out["build.json"])
    for listings in b["papers"].values():
        for f in listings:
            for a in f.get("audits", []):
                a.pop("read_at", None)
    out["build.json"] = json.dumps(b, sort_keys=True).encode()
    return out


def audit_requests(asked):
    return [u[len(URL):] for u in asked if u.startswith(URL)]


def test_a_second_build_takes_the_audits_files_from_what_it_kept(tmp_path, monkeypatch, host):
    cache = tmp_path / "kept"
    first, site_one = run(tmp_path, "one", cache, monkeypatch)
    fresh = audit_requests(host["asked"])
    assert first["audits"]["curated:toy-map"]["example/toy-map"]["state"] == "loaded"
    assert len(fresh) > 30
    host["asked"].clear()
    second, site_two = run(tmp_path, "two", cache, monkeypatch)
    # Only the descriptor and the index, each read twice (before and after, as a fresh read).
    assert sorted(audit_requests(host["asked"])) == ["audit.json", "audit.json",
                                                    "data/index.json", "data/index.json"]
    assert claims.KEPT == {"audit.example": {"audits": 1, "files": len(fresh) - 4}}
    # The same site as from the fresh read.
    assert without_read_times(site_one) == without_read_times(site_two)
    a, b = (s["audits"]["curated:toy-map"]["example/toy-map"] for s in (first, second))
    a.pop("read_at"), b.pop("read_at")
    assert a == b


def test_a_new_publication_is_read_in_full(tmp_path, monkeypatch, host):
    cache = tmp_path / "kept"
    run(tmp_path, "one", cache, monkeypatch)
    fresh = len(audit_requests(host["asked"]))
    host["asked"].clear()
    d = json.loads((host["root"] / "audit.json").read_text())
    d["created"] = "2026-12-01T00:00:00+00:00"   # exported again: another publication
    (host["root"] / "audit.json").write_text(json.dumps(d))
    run(tmp_path, "two", cache, monkeypatch)
    assert len(audit_requests(host["asked"])) == fresh
    # The earlier publication's copy was not used, so it is gone.
    assert len([p for a in cache.iterdir() for p in a.iterdir()]) == 1


def test_a_kept_copy_that_fails_a_check_is_read_afresh(tmp_path, monkeypatch, host):
    cache = tmp_path / "kept"
    _, site_one = run(tmp_path, "one", cache, monkeypatch)
    fresh = len(audit_requests(host["asked"]))
    # Spoil one kept declaration record: its key is its digest, so MachineChecked refuses it.
    decl = next(cache.rglob("data/decls/*.json"))
    decl.write_text(json.dumps({"spoilt": True}))
    host["asked"].clear()
    logged = []
    snap = prepare.prepare(registry(tmp_path / "two", PAPER), tmp_path / "two" / "snapshot",
                           None, log=logged.append, previous={}, audit_cache=cache)
    assert snap["audits"]["curated:toy-map"]["example/toy-map"]["state"] == "loaded"
    assert any("failed a check" in m for m in logged)
    assert len(audit_requests(host["asked"])) >= fresh
    assert json.loads(decl.read_text()) != {"spoilt": True}
    with monkeypatch.context() as m:
        no_network(m)
        build.build(tmp_path / "two" / "out", reader(tmp_path / "two"), tmp_path / "two" / "snapshot")
    assert without_read_times(site_one) == without_read_times(tree(tmp_path / "two" / "out"))


def test_without_a_cache_every_build_reads_in_full(tmp_path, monkeypatch, host):
    run(tmp_path, "one", None, monkeypatch)
    fresh = len(audit_requests(host["asked"]))
    host["asked"].clear()
    run(tmp_path, "two", None, monkeypatch)
    assert len(audit_requests(host["asked"])) == fresh and claims.KEPT == {}


def test_a_kept_file_name_never_leaves_its_directory(tmp_path):
    k = claims.Kept(tmp_path, URL)
    k.open("pub")
    for bad in (URL + "../x.json", URL + "data/../../x", "https://elsewhere.example/x.json",
                URL + "data//x.json", URL + "data/x?y=1"):
        assert k._path(bad) is None
    assert k._path(URL + "data/decls/a.json").is_relative_to(tmp_path)
