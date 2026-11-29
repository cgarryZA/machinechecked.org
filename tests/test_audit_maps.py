"""Each listed audit's map of its formalisation (`machinechecked/atlas@1`) on its paper's page:
the counts its descriptor lists, checked against the map document on the audit's own host and
against the audit, shown under the audit's line with a link to its Map view; nothing for an
audit without a map; why, for one that cannot be shown.

The three audits (`fixtures/map-audit/`) are made by `fixtures/make_map_audits.py` with
MachineChecked's own export, from its synthetic toy paper with a synthetic module added, at
commits of a synthetic repository `example/toy-map`: `mapped/` lists a map of thirty
declarations, `no-map/` publishes no Lean and so no map, and `other-commit/` is `mapped/` with
the map document's project commit changed (the one value that script alters). Their descriptors
name the public paper by its address, the PDF of the curated paper `curated:toy-map`.

The tests marked `needs_map_support` run when the installed MachineChecked reads the map (a
release after 0.1.27); with an older one the map is reported as unsupported, which the other
tests check."""

import html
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

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "map-audit"
REPO = "example/toy-map"
BASE = "https://audit.example/toy-map/"
MAPPED, NO_MAP, OTHER = (BASE + n + "/" for n in ("mapped", "no-map", "other-commit"))
PDF_URL = "https://paper.example/toy-map.pdf"

needs_map_support = pytest.mark.skipif(
    atlasmap.support() is None,
    reason="the installed MachineChecked does not read machinechecked/atlas@1")


def paper(*urls):
    return {"id": "curated:toy-map", "title": "A Toy Paper on Even and Triangular Numbers",
            "authors": ["A synthetic example"], "listing": "curated", "links": {"pdf": PDF_URL},
            "formalisations": [{"repository": REPO, "commit": "9" * 40,
                                "stated_by": {"source": "curated"},
                                "audits": [{"url": u, "author": "A. Author"} for u in urls]}]}


@pytest.fixture
def served(tmp_path, monkeypatch):
    """The audits, copied so that a test may change them (`roots`: address → directory), and
    the addresses read (`roots["read"]`); anything else is offline."""
    roots = {}
    for url in (MAPPED, NO_MAP, OTHER):
        roots[url] = tmp_path / "served" / url.rstrip("/").rsplit("/", 1)[1]
        shutil.copytree(FIXTURES / roots[url].name, roots[url])
    read = []

    def fetch(url, limit=100_000_000, headers=None):
        read.append(url)
        for base, root in roots.items():
            if url.startswith(base) and (root / url[len(base):]).is_file():
                return (root / url[len(base):]).read_bytes()
        raise OSError(f"offline: {url}")
    monkeypatch.setattr(claims, "fetch", fetch)
    monkeypatch.setattr(claims, "alignment", lambda repo, commit: None)
    return {**roots, "read": read}


def descriptor(name: str) -> dict:
    return json.loads((FIXTURES / name / "audit.json").read_text())


def edit(root: Path, path: str, change) -> None:
    f = root / path
    doc = json.loads(f.read_text())
    change(doc)
    f.write_text(json.dumps(doc))


def loaded(p: dict) -> dict:
    audits = claims.audits_for(p, log=lambda m: None)
    build.label_audits(p, audits)
    return audits


def line(p: dict, n: int = 0) -> str:
    return papers.audit_line(p["formalisations"][0]["audits"][n], True)


# -- what the fixtures are ---------------------------------------------------------------------

def test_the_fixtures_are_the_tools_exports_with_one_value_changed():
    mapped, other = descriptor("mapped"), descriptor("other-commit")
    assert mapped["map"]["declarations"] == 30 and mapped == other
    assert "map" not in descriptor("no-map")
    a = json.loads((FIXTURES / "mapped" / "data" / "atlas.json").read_text())
    b = json.loads((FIXTURES / "other-commit" / "data" / "atlas.json").read_text())
    assert a["project"]["commit"] == mapped["formalisation"]["commit"] != b["project"]["commit"]
    assert {**b, "project": a["project"]} == a
    assert any("<img" in c["label"] for c in a["clusters"]["list"])
    for name in ("mapped", "other-commit"):
        files = {f.relative_to(FIXTURES / name).as_posix()
                 for f in (FIXTURES / name).rglob("*") if f.is_file()}
        assert files == {f.relative_to(FIXTURES / "mapped").as_posix()
                         for f in (FIXTURES / "mapped").rglob("*") if f.is_file()}
    idx = json.loads((FIXTURES / "no-map" / "data" / "index.json").read_text())
    assert "atlas" not in idx and idx["atlas_unavailable"]


# -- an audit without a map, and a map that is not shown ---------------------------------------

def test_an_audit_without_a_map_has_no_map_line(served):
    p = paper(NO_MAP)
    got = loaded(p)[REPO]
    assert got["state"] == "loaded" and "map" not in got
    assert "Map" not in line(p) and 'class="map' not in line(p)
    assert not any(u.endswith("atlas.json") for u in served["read"])


def test_a_map_this_sites_machinechecked_does_not_read_keeps_its_audit(served, monkeypatch):
    monkeypatch.setattr(atlasmap, "support", lambda: None)
    p = paper(MAPPED)
    got = loaded(p)[REPO]
    assert got["state"] == "loaded" and got["claims"]
    assert got["map"]["state"] == "unsupported"
    assert "does not read machinechecked/atlas@1" in got["map"]["detail"]
    assert "Map unsupported:" in line(p) and "declarations" not in line(p).split("Map ")[1][:40]


@needs_map_support
@pytest.mark.parametrize("change, detail", [
    (lambda root: edit(root, "data/atlas.json",
                       lambda d: d["project"].update(commit="0" * 40)),
     "another project commit"),
    (lambda root: edit(root, "data/atlas.json", lambda d: d.update(release="r-other")),
     "another release"),
    (lambda root: edit(root, "data/atlas.json",
                       lambda d: d["project"].update(repository="someone/else")),
     "another repository"),
    (lambda root: edit(root, "audit.json", lambda d: d["map"].update(release="r-other")),
     "another release"),
    (lambda root: edit(root, "audit.json", lambda d: d["map"].update(declarations=31)),
     "other declarations or dependencies"),
    (lambda root: edit(root, "data/index.json", lambda d: d.pop("atlas")),
     "does not name the map"),
])
def test_a_map_whose_pins_or_counts_differ_from_its_audit_is_incompatible(served, change,
                                                                         detail):
    change(served[MAPPED])
    p = paper(MAPPED)
    got = loaded(p)[REPO]
    assert got["state"] == "loaded"
    assert got["map"]["state"] == "incompatible" and detail in got["map"]["detail"]
    assert f"Map incompatible: {html.escape(got['map']['detail'])}" in line(p)
    assert "#/r/" not in line(p).split("Map incompatible")[1].split("<div")[0]


@needs_map_support
def test_the_fixture_whose_map_names_another_commit_is_incompatible(served):
    p = paper(OTHER)
    got = loaded(p)[REPO]
    assert got["state"] == "loaded" and got["claims"]
    assert got["map"] == {
        "state": "incompatible", "descriptor": OTHER + "audit.json",
        "url": OTHER + "data/atlas.json", "text": OTHER + "data/atlas-text.json",
        "schema": atlasmap.SCHEMA,
        "detail": "The map names another project commit than its audit."}
    assert "Map incompatible: The map names another project commit than its audit." in line(p)
    assert "30 declarations" not in line(p)


@needs_map_support
def test_a_map_that_cannot_be_read_keeps_its_audit(served):
    (served[MAPPED] / "data" / "atlas.json").unlink()
    p = paper(MAPPED)
    got = loaded(p)[REPO]
    assert got["state"] == "loaded" and got["map"]["state"] == "unavailable"
    (served[MAPPED] / "data" / "atlas.json").write_text("{not json")
    assert loaded(paper(MAPPED))[REPO]["map"]["state"] == "unreadable"
    edit(served[MAPPED], "audit.json", lambda d: d["map"].update(declarations="many"))
    got = loaded(paper(MAPPED))[REPO]["map"]
    assert got["state"] == "unreadable" and "declarations" in got["detail"]


# -- an audit with a map -----------------------------------------------------------------------

@needs_map_support
def test_an_audit_with_a_map_shows_its_descriptors_counts_with_their_source(served):
    p = paper(MAPPED)
    got = loaded(p)[REPO]
    d = descriptor("mapped")
    m = got["map"]
    assert m["state"] == "loaded"
    assert (m["declarations"], m["dependencies"]) == (d["map"]["declarations"],
                                                     d["map"]["dependencies"])
    assert (m["release"], m["commit"], m["repository"]) == (
        d["release"], d["formalisation"]["commit"], REPO)
    assert m["sources"] == {"declarations": MAPPED + "audit.json#map.declarations",
                            "dependencies": MAPPED + "audit.json#map.dependencies",
                            "checked": MAPPED + "data/atlas.json#counts"}
    shown = line(p)
    view = f'{papers.reader_url(MAPPED)}#/r/{d["release"]}/map'
    assert f'<a href="{view}">Map: 30 declarations, 42 dependencies</a>' in shown
    assert "not evidence about the paper" in shown
    assert f'<a href="{MAPPED}audit.json">its descriptor</a>' in shown
    assert f"A. Author's audit of <code>{REPO}</code>" in shown
    assert f'at commit <code>{d["formalisation"]["commit"][:12]}</code>' in shown
    block = shown.split('<div class="map small">')[1].split("</div>")[0]
    assert "dead" not in block.lower() and "%" not in block.split("</a>", 1)[1]


@needs_map_support
def test_large_counts_are_shown_as_the_descriptor_gives_them(served):
    def big(d):
        d["counts"].update(declarations=5400, dependencies=29000)
    edit(served[MAPPED], "data/atlas.json", big)
    edit(served[MAPPED], "audit.json",
         lambda d: d["map"].update(declarations=5400, dependencies=29000))
    p = paper(MAPPED)
    loaded(p)
    assert "Map: 5,400 declarations, 29,000 dependencies</a>" in line(p)


@needs_map_support
def test_the_map_line_is_in_the_pages_plain_html_and_the_snapshot_keeps_its_source(
        tmp_path, monkeypatch, served):
    snap = prepare.prepare(registry(tmp_path, paper(MAPPED, NO_MAP, OTHER)),
                           tmp_path / "snapshot", None, log=lambda m: None)
    recs = snap["audits"]["curated:toy-map"]
    assert recs[REPO]["map"]["sources"]["declarations"] == MAPPED + "audit.json#map.declarations"
    assert "map" not in recs[f"{REPO}@2"]
    assert recs[f"{REPO}@3"]["map"]["state"] == "incompatible"
    no_network(monkeypatch)
    r = reader(tmp_path)
    build.build(tmp_path / "a", r, tmp_path / "snapshot")
    build.build(tmp_path / "b", r, tmp_path / "snapshot")
    assert tree(tmp_path / "a") == tree(tmp_path / "b")
    page = (tmp_path / "a" / "papers" / "toy-map" / "index.html").read_text()
    assert page.count("Map: 30 declarations, 42 dependencies") == 1
    assert page.count("Map incompatible: The map names another project commit") == 1
    built = json.loads((tmp_path / "a" / "build.json").read_text())
    assert [a.get("map") for a in built["papers"]["curated:toy-map"][0]["audits"]] == [
        {"state": "loaded", "declarations": 30, "dependencies": 42}, None,
        {"state": "incompatible"}]


# -- for agents: the map's data, llms.txt and the sitemap --------------------------------------

@needs_map_support
def test_a_mapped_audit_links_its_map_document_and_others_do_not(served):
    p = paper(MAPPED, NO_MAP, OTHER)
    loaded(p)
    with_map, without, other = (line(p, n) for n in range(3))
    assert with_map.count("data-map-data") == 1
    assert (f'<a href="{MAPPED}data/atlas.json" type="application/json" data-map-data>'
            f'map data (<code>{atlasmap.SCHEMA}</code>)</a>') in with_map
    assert "data-map-data" not in without and "atlas.json" not in without
    assert "data-map-data" not in other


def test_llms_txt_says_where_an_audits_map_is_and_what_an_edge_means(tmp_path, monkeypatch,
                                                                     served):
    text = (ROOT / "llms.txt").read_text()
    section = text.split("## Maps of formalisations", 1)[1].split("\n## ", 1)[0]
    for said in (atlasmap.SCHEMA, "machinechecked/atlas-text@1", "`data/atlas.json`",
                 "(`audit.json`) under `map`", "`depends_on`", "`depended_on_by`",
                 "Lean's term for one declaration mentions another",
                 "not evidence about the paper", "links each audit's map document"):
        assert said in section
    assert "dead" not in section.lower()
    known = atlasmap.support()
    if known:
        entry = known["entry"]["properties"]
        assert entry["data"]["const"] == "data/atlas.json"
        assert {"declarations", "dependencies"} <= set(known["entry"]["required"])
    prepare.prepare(registry(tmp_path, paper(MAPPED)), tmp_path / "snapshot", None,
                    log=lambda m: None)
    no_network(monkeypatch)
    build.build(tmp_path / "out", reader(tmp_path), tmp_path / "snapshot")
    assert (tmp_path / "out" / "llms.txt").read_text() == text


def test_the_sitemap_is_the_same_with_and_without_a_map(tmp_path, monkeypatch, served):
    maps = {}
    for name, url in (("with", MAPPED), ("without", NO_MAP)):
        prepare.prepare(registry(tmp_path / name, paper(url)), tmp_path / name / "snapshot",
                        None, log=lambda m: None)
    no_network(monkeypatch)
    for name in ("with", "without"):
        build.build(tmp_path / name / "out", reader(tmp_path / name), tmp_path / name / "snapshot")
        maps[name] = (tmp_path / name / "out" / "sitemap.xml").read_text()
    assert maps["with"] == maps["without"]
    assert "atlas" not in maps["with"] and "/map" not in maps["with"]


# -- for the browser test ----------------------------------------------------------------------

def browser_site(out: Path, reader_dir: Path, work: Path) -> None:
    """The site `tests/site.test.mjs` opens: one paper per fixture audit (`curated:toy-map`
    with the map, `curated:toy-map-plain` without, `curated:toy-map-other` whose map names
    another commit), built by the site's own code from a snapshot, the audits read at their
    addresses under `BASE` from the fixtures."""
    roots = {MAPPED: FIXTURES / "mapped", NO_MAP: FIXTURES / "no-map",
             OTHER: FIXTURES / "other-commit"}

    def fetch(url, limit=100_000_000, headers=None):
        for base, root in roots.items():
            if url.startswith(base) and (root / url[len(base):]).is_file():
                return (root / url[len(base):]).read_bytes()
        raise OSError(f"offline: {url}")
    claims.fetch, claims.alignment = fetch, lambda repo, commit: None
    entries = [{**paper(url), "id": pid} for pid, url in (
        ("curated:toy-map", MAPPED), ("curated:toy-map-plain", NO_MAP),
        ("curated:toy-map-other", OTHER))]
    prepare.prepare(registry(work, *entries), work / "snapshot", None, log=lambda m: None)
    build.build(out, reader_dir, work / "snapshot")
    # The landing page with its map section naming the mapped audit, and (`without/`) with the
    # audit gone from the registry. The pictures are stand-ins, the demo's own previews: the
    # browser test checks the page at both widths, not the picture.
    import landing
    d = descriptor("mapped")
    for where, listed in ((out, entries), (out / "without", entries[1:])):
        shutil.copytree(ROOT / "site", where, dirs_exist_ok=True)
        cfg = json.loads((ROOT / "site" / landing.CONFIG).read_text())
        cfg.update(paper="curated:toy-map", repository=REPO, audit=MAPPED, made={
            "release": d["release"], "commit": d["formalisation"]["commit"], "repository": REPO,
            "declarations": d["map"]["declarations"], "dependencies": d["map"]["dependencies"],
            "main_results": None})
        (where / landing.CONFIG).write_text(json.dumps(cfg))
        for name in landing.IMAGES:
            shutil.copyfile(ROOT / "site" / f"preview-{name}.webp", where / cfg["images"][name])
        landing.write(where, listed)
