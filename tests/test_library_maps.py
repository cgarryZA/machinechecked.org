"""A map shown with what it builds on (#74): the libraries a listed audit's map names as
neighbours, read from the audit's own outside part (`machinechecked/atlas-outside@1`), checked
against its map, shown on the paper's page with a link that opens the map with them; and a page
(`/maps/`) listing the registered audits whose maps name one another, written only when the
registry has such a set.

The audits (`fixtures/library-audit/`) are made by `fixtures/make_library_audits.py` with
MachineChecked's own export, from two synthetic projects: `ladder/` (the toy paper with a module
that uses a library `ToyBase`, built against its first commit, naming its map at `BASE_MAP`),
`base-built/` (`ToyBase` at that first commit) and `base/` (`ToyBase` at its second commit, which
lacks a declaration the toy paper uses). Nothing in them is changed by hand.

The tests marked `needs_outside_support` run when the installed MachineChecked reads the outside
part (a release after 0.1.29)."""

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import atlasmap  # noqa: E402
import build  # noqa: E402
import claims  # noqa: E402
import papers  # noqa: E402
import prepare  # noqa: E402
from test_snapshot import no_network, reader, registry, tree  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "library-audit"
LADDER, BASE = "https://audit.example/toy-ladder/", "https://audit.example/toy-base/"
BASE_MAP = BASE + "data/atlas.json"

needs_outside_support = pytest.mark.skipif(
    atlasmap.support() is None or atlasmap.outside_schema() is None,
    reason="the installed MachineChecked does not read machinechecked/atlas-outside@1")


def entry(pid, title, repo, url, author, pdf):
    return {"id": pid, "title": title, "authors": ["A synthetic example"], "listing": "curated",
            "links": {"pdf": pdf},
            "formalisations": [{"repository": repo, "commit": "9" * 40,
                                "stated_by": {"source": "curated"},
                                "audits": [{"url": url, "author": author}]}]}


def ladder():
    return entry("curated:toy-ladder", "A Toy Paper on Even and Triangular Numbers",
                 "example/toy-ladder", LADDER, "A. Author", "https://paper.example/toy-ladder.pdf")


def base():
    return entry("curated:toy-base", "A Toy Base Library", "example/toy-base", BASE,
                 "B. Author", "https://paper.example/toy-base.pdf")


def serve(roots: dict):
    def fetch(url, limit=100_000_000, headers=None):
        for at, root in roots.items():
            if url.startswith(at) and (root / url[len(at):]).is_file():
                return (root / url[len(at):]).read_bytes()
        raise OSError(f"offline: {url}")
    return fetch


@pytest.fixture
def served(tmp_path, monkeypatch):
    """The audits, copied so that a test may change them; the base library's address serves
    `base/` (another revision than the toy paper was built against)."""
    roots = {}
    for url, name in ((LADDER, "ladder"), (BASE, "base")):
        roots[url] = tmp_path / "served" / name
        shutil.copytree(FIXTURES / name, roots[url])
    monkeypatch.setattr(claims, "fetch", serve(roots))
    monkeypatch.setattr(claims, "alignment", lambda repo, commit: None)
    return roots


def loaded(*ps):
    for p in ps:
        build.label_audits(p, claims.audits_for(p, log=lambda m: None))
    return atlasmap.annotate(list(ps))


def line(p):
    return papers.audit_line(p["formalisations"][0]["audits"][0], True)


def edit(root: Path, path: str, change) -> None:
    f = root / path
    doc = json.loads(f.read_text())
    change(doc)
    f.write_text(json.dumps(doc))


def test_the_fixtures_are_the_tools_exports():
    part = json.loads((FIXTURES / "ladder" / "data" / "atlas-outside.json").read_text())
    atlas = json.loads((FIXTURES / "ladder" / "data" / "atlas.json").read_text())
    index = json.loads((FIXTURES / "ladder" / "data" / "index.json").read_text())
    assert atlas["outside"] == index["atlas_outside"] == "data/atlas-outside.json"
    assert part["release"] == atlas["release"]
    [nb] = part["neighbours"]
    assert nb["library"] == "ToyBase" and nb["atlas"] == BASE_MAP
    built = json.loads((FIXTURES / "base-built" / "audit.json").read_text())
    later = json.loads((FIXTURES / "base" / "audit.json").read_text())
    assert nb["commit"] == built["formalisation"]["commit"] != later["formalisation"]["commit"]
    names = set(part["declarations"]["name"])
    have = set(json.loads((FIXTURES / "base" / "data" / "atlas.json").read_text())
               ["declarations"]["name"])
    had = set(json.loads((FIXTURES / "base-built" / "data" / "atlas.json").read_text())
              ["declarations"]["name"])
    assert names <= had and names - have == {"ToyBase.old_bound"}
    for name in ("base", "base-built"):
        assert "atlas_outside" not in json.loads(
            (FIXTURES / name / "data" / "index.json").read_text())


@needs_outside_support
def test_a_paper_page_links_its_map_with_what_it_builds_on(served):
    p, b = ladder(), base()
    sets = loaded(p, b)
    a = p["formalisations"][0]["audits"][0]
    part = a["map"]["outside"]
    assert part["state"] == "loaded" and part["url"] == LADDER + "data/atlas-outside.json"
    [nb] = part["neighbours"]
    assert nb["library"] == "ToyBase" and nb["atlas"] == BASE_MAP and nb["declarations"] == 5
    shown = line(p)
    bm = b["formalisations"][0]["audits"][0]["map"]
    # The library's map is a registered audit's: its release, with where it was read.
    assert nb["release"] == bm["release"]
    assert nb["sources"] == {"release": BASE_MAP + "#release"}
    view = (f'{papers.reader_url(LADDER)}#/r/{a["map"]["release"]}/map'
            f'?with=ToyBase@{bm["release"]}')
    assert f'<a href="{view}">With what it builds on: ToyBase</a>' in shown
    assert f'<a href="{BASE_MAP}" type="application/json">as this audit names it</a>' in shown
    assert f'built against commit <code>{nb["commit"][:12]}</code>' in shown
    assert "it uses 5 declarations of it" in shown
    # Named with that audit's attribution.
    assert (f'Listed here: <a href="/papers/toy-base/">A Toy Base Library</a>, B. Author\'s audit '
            f'of <code>example/toy-base</code> at commit <code>{bm["commit"][:12]}</code>, '
            f'release <code>{bm["release"]}</code>.') in shown
    assert "nothing is counted across them" in shown
    assert '<a href="/maps/">Maps of related formalisations</a>' in shown
    # The base library builds on nothing: no such link on its page.
    assert "With what it builds on" not in line(b) and "/maps/" in line(b)
    assert [[x[0]["id"] for x in s] for s in sets] == [["curated:toy-ladder", "curated:toy-base"]]


@needs_outside_support
def test_the_neighbours_maps_are_not_read_when_the_site_builds(served, monkeypatch):
    read = []
    fetch = claims.fetch
    monkeypatch.setattr(claims, "fetch", lambda url, *a, **k: read.append(url) or fetch(url, *a, **k))
    loaded(ladder())
    assert LADDER + "data/atlas-outside.json" in read
    assert not any(u.startswith(BASE) for u in read)


@needs_outside_support
@pytest.mark.parametrize("change, state, detail", [
    (lambda r: edit(r, "data/atlas-outside.json", lambda d: d.update(release="r-other")),
     "incompatible", "another release than its map"),
    (lambda r: edit(r, "data/index.json", lambda d: d.pop("atlas_outside")),
     "incompatible", "different outside parts"),
    (lambda r: (r / "data" / "atlas-outside.json").unlink(), "unavailable", "could not be read"),
    (lambda r: edit(r, "data/atlas-outside.json", lambda d: d.update(neighbours="ToyBase")),
     "unreadable", "not valid at neighbours"),
    (lambda r: edit(r, "data/atlas-outside.json", lambda d: d.update(schema="other@1")),
     "unsupported", "format is not machinechecked/atlas-outside@1"),
])
def test_an_outside_part_that_fails_its_check_gives_no_link(served, change, state, detail):
    change(served[LADDER])
    p = ladder()
    loaded(p)
    a = p["formalisations"][0]["audits"][0]
    assert a["map"]["state"] == "loaded"
    part = a["map"]["outside"]
    assert part["state"] == state and detail in part["detail"]
    shown = line(p)
    assert "With what it builds on" not in shown and "?with=" not in shown
    assert f'data-outside-state="{state}"' in shown and "Map: 20 declarations" in shown


@needs_outside_support
def test_a_map_without_an_outside_part_or_neighbours_has_no_link(served):
    for root in served.values():
        edit(root, "data/index.json", lambda d: d.pop("atlas_outside", None))
        edit(root, "data/atlas.json", lambda d: d.pop("outside", None))
    p = ladder()
    loaded(p)
    m = p["formalisations"][0]["audits"][0]["map"]
    # The map document changed, so its counts still match but it names no outside part.
    assert "outside" not in m and "With what it builds on" not in line(p)


@needs_outside_support
def test_a_neighbour_address_that_is_not_https_is_not_linked(served):
    edit(served[LADDER], "data/atlas-outside.json",
         lambda d: d["neighbours"][0].update(atlas="javascript:alert(1)"))
    p = ladder()
    loaded(p)
    shown = line(p)
    assert 'href="javascript' not in shown and "<code>javascript:alert(1)</code>" in shown


@needs_outside_support
def test_the_page_of_related_maps_exists_only_for_a_set(tmp_path, monkeypatch, served):
    for name, entries in (("set", [ladder(), base()]), ("alone", [ladder()])):
        prepare.prepare(registry(tmp_path / name, *entries), tmp_path / name / "snapshot", None,
                        log=lambda m: None)
    no_network(monkeypatch)
    for name in ("set", "alone"):
        build.build(tmp_path / name / "out", reader(tmp_path / name), tmp_path / name / "snapshot")
    page = (tmp_path / "set" / "out" / "maps" / "index.html").read_text()
    assert page.count("<li data-map=") == 2
    assert "A. Author's audit of <code>example/toy-ladder</code>" in page
    assert "B. Author's audit of <code>example/toy-base</code>" in page
    assert page.count("with what it builds on: ToyBase") == 1
    assert "nothing is counted across them" in page
    assert "https://machinechecked.org/maps/" in (tmp_path / "set" / "out" / "sitemap.xml").read_text()
    built = json.loads((tmp_path / "set" / "out" / "build.json").read_text())
    assert built["papers"]["curated:toy-ladder"][0]["audits"][0]["map"]["outside"] == {
        "state": "loaded", "neighbours": ["ToyBase"]}
    # Without the base library's audit in the registry, no set: no page, and nothing links to it.
    alone = tmp_path / "alone" / "out"
    assert not (alone / "maps").exists()
    assert "/maps/" not in (alone / "papers" / "toy-ladder" / "index.html").read_text()
    page = (alone / "papers" / "toy-ladder" / "index.html").read_text()
    # Its library's map is no registered audit's here: its release is not known, nor written.
    assert "?with=ToyBase\">With what it builds on: ToyBase" in page and "ToyBase@" not in page
    index = json.loads((alone / "papers" / "toy-ladder" / "data" / "index.json").read_text())
    [nb] = index["paper"]["formalisations"][0]["audits"][0]["map"]["outside"]["neighbours"]
    assert "release" not in nb
    written = json.loads((tmp_path / "set" / "out" / "papers" / "toy-ladder" / "data" /
                          "index.json").read_text())
    [nb] = written["paper"]["formalisations"][0]["audits"][0]["map"]["outside"]["neighbours"]
    assert nb["release"] == json.loads((FIXTURES / "base" / "audit.json").read_text())["release"]


def test_the_registry_today_has_no_set_of_related_maps():
    assert atlasmap.related(papers.load(ROOT / "registry")) == []


# -- for the browser test ----------------------------------------------------------------------

def browser_site(out: Path, reader_dir: Path, work: Path) -> None:
    """The site `tests/site.test.mjs` opens for #74: the toy paper and the base library, each
    with its audit, built by the site's own code from a snapshot; the base library's address
    serves `base/`."""
    roots = {LADDER: FIXTURES / "ladder", BASE: FIXTURES / "base"}
    claims.fetch, claims.alignment = serve(roots), lambda repo, commit: None
    prepare.prepare(registry(work, ladder(), base()), work / "snapshot", None, log=lambda m: None)
    build.build(out, reader_dir, work / "snapshot")


def test_llms_txt_says_where_what_a_map_builds_on_is():
    section = (ROOT / "llms.txt").read_text().split("## Maps of formalisations", 1)[1]
    section = section.split("\n## ", 1)[0]
    for said in (atlasmap.OUTSIDE, "`neighbours`", "the map's `outside`",
                 "https://machinechecked.org/maps/", "nothing is counted across them"):
        assert said in section
    known = atlasmap.outside_schema()
    if known:
        assert known["properties"]["schema"]["const"] == atlasmap.OUTSIDE
        assert "neighbours" in known["required"]
