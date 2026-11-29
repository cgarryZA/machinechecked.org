"""The sky (#77): the index of every listed formalisation, read from each audit's map summary
(`scripts/sky_summary.py`, whose shape is assumed until MachineChecked writes it), its places,
and the page holding it as a table and a card per project.

The fixtures (`fixtures/sky/`) are made by `fixtures/make_sky_summaries.py`: #77's example of four
projects, and twenty synthetic projects with one more for the stability test. The summary's
reading from an audit is checked on the map fixture `fixtures/map-audit/mapped/`, given a summary
at test time (the tool does not export one yet)."""

import html
import json
import math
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
import sky  # noqa: E402
import sky_summary  # noqa: E402
from test_snapshot import no_network, reader, registry  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def fixture(name: str) -> tuple[list[dict], dict]:
    """The registry entries of a sky fixture, and their audits as loaded, each with its summary."""
    entries = json.loads((FIXTURES / "sky" / f"{name}.json").read_text())
    ps, loaded = [], {}
    for x in entries:
        p = x["paper"]
        ps.append(p)
        f = p["formalisations"][0]
        if x["summary"]:
            a = f["audits"][0]
            a.update(state="loaded", commit=f["commit"], release=x["summary"]["release"],
                     map={"state": "loaded"})
            loaded[p["id"]] = {f["repository"]: {
                "state": "loaded", "summary": {"state": "loaded", "summary": x["summary"],
                                               "url": a["url"] + "data/atlas-summary.json"}}}
    return ps, loaded


def by_id(doc):
    return {r["id"]: r for r in doc["projects"]}


# -- the index ----------------------------------------------------------------------------------

def test_the_example_lists_three_maps_and_one_point_without():
    ps, loaded = fixture("example")
    doc = sky.index(ps, loaded)
    assert doc["schema"] == sky.SCHEMA and doc["summary_schema"] == sky_summary.SCHEMA
    p = by_id(doc)
    assert {k: r["state"] for k, r in p.items()} == {
        "example/toy-base": "mapped", "example/toy-paper": "mapped",
        "example/toy-other": "mapped", "example/toy-unmapped": "listed"}
    assert p["example/toy-unmapped"]["detail"] == "No audit of it is published."
    # What toy-paper builds on, joined to the listed project, with its own summary's counts.
    [b] = p["example/toy-paper"]["builds_on"]
    assert (b["project"], b["declarations"], b["uses"]) == ("example/toy-base", 3, 7)
    assert p["example/toy-base"]["built_on_by"] == [
        {"project": "example/toy-paper", "library": "ToyBase", "declarations": 3, "uses": 7}]
    # Mathlib's areas, each with what each project uses there, never summed.
    order = next(a for a in doc["areas"] if a["area"] == "Order")
    assert [(u["project"], u["declarations"]) for u in order["used_by"]] == [
        ("example/toy-base", 12), ("example/toy-other", 4), ("example/toy-paper", 12)]
    assert set(order) == {"area", "x", "y", "used_by"}
    # Its card's links: the paper's page, the repository at its commit, and the map.
    r = p["example/toy-paper"]
    assert r["papers"] == [{"id": "curated:toy-paper", "page": "/papers/toy-paper/",
                            "title": "A Toy Paper on Even and Triangular Numbers"}]
    assert r["map"] == (papers.reader_url("https://audit.example/toy-paper/")
                        + f"#/r/{r['release']}/map")
    assert "status" not in json.dumps(doc["projects"] + doc["areas"]).lower()


def test_places_put_what_builds_on_another_beside_it_and_shared_areas_near():
    ps, loaded = fixture("example")
    p = by_id(sky.index(ps, loaded))
    dist = lambda a, b: math.hypot(p[a]["x"] - p[b]["x"], p[a]["y"] - p[b]["y"])  # noqa: E731
    assert dist("example/toy-paper", "example/toy-base") <= sky.BESIDE + sky.SPACING
    for a in p.values():
        for b in p.values():
            if a is not b:
                assert math.hypot(a["x"] - b["x"], a["y"] - b["y"]) >= sky.SPACING - 0.02
    # toy-other uses only Order: it sits towards that area.
    ox, oy = sky.area_place("Order")
    o = p["example/toy-other"]
    assert math.hypot(o["x"] - sky.TOWARDS * ox, o["y"] - sky.TOWARDS * oy) <= 3 * sky.SPACING


def test_places_are_the_same_every_time_and_in_any_order():
    ps, loaded = fixture("twenty")
    a = sky.index(ps, loaded)
    b = sky.index(list(reversed(json.loads(json.dumps(ps)))), loaded)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


AREAS = sorted({a["area"] for x in json.loads((FIXTURES / "sky" / "twenty.json").read_text())
                if x["summary"] for a in x["summary"]["mathlib"]["areas"]})


@pytest.mark.parametrize("areas", [(), *[(a,) for a in AREAS],
                                   *[(a, b) for a in AREAS for b in AREAS if a < b]])
def test_adding_one_project_moves_no_other_by_more_than_the_bound(areas):
    ps, loaded = fixture("twenty")
    base = [p for p in ps if p["id"] != "curated:extra"]
    assert len(base) == 20
    extra = loaded["curated:extra"]["example/extra"]["summary"]["summary"]
    extra["mathlib"]["areas"] = [{"area": a, "declarations": 3, "uses": 5} for a in areas]
    before = by_id(sky.index(json.loads(json.dumps(base)), loaded))
    after = by_id(sky.index(json.loads(json.dumps(ps)), loaded))
    moves = {k: math.hypot(after[k]["x"] - r["x"], after[k]["y"] - r["y"])
             for k, r in before.items()}
    assert max(moves.values()) <= sky.MOVE_BOUND, moves
    # Every area keeps its place whatever is listed.
    assert all(a["x"] == round(sky.area_place(a["area"])[0], 2)
               for a in sky.index(ps, loaded)["areas"])


# -- the summary, read from an audit ------------------------------------------------------------

MAPPED = "https://audit.example/toy-map/mapped/"


@pytest.fixture
def summarised(tmp_path, monkeypatch):
    """The map fixture with a summary in the assumed shape beside its map, named by its
    descriptor; anything else is offline."""
    root = tmp_path / "mapped"
    shutil.copytree(FIXTURES / "map-audit" / "mapped", root)
    d = json.loads((root / "audit.json").read_text())
    d["map"]["summary"] = "data/atlas-summary.json"
    (root / "audit.json").write_text(json.dumps(d))
    atlas = json.loads((root / "data" / "atlas.json").read_text())
    s = {"schema": sky_summary.SCHEMA, "release": d["release"],
         "project": {"name": atlas["project"]["name"], "title": None,
                     "repository": "example/toy-map", "commit": d["formalisation"]["commit"]},
         "atlas": "data/atlas.json",
         "counts": {"declarations": d["map"]["declarations"],
                    "dependencies": d["map"]["dependencies"],
                    "clusters": len(atlas["clusters"]["list"])},
         "main_results": [atlas["declarations"]["name"][i]
                          for i in atlas["main_results"]["declarations"]],
         "builds_on": [], "mathlib": {"commit": None, "areas": []},
         "thumbnail": {"rule": "every declaration",
                       "clusters": [{"label": c["label"], "family": c["family"]}
                                    for c in atlas["clusters"]["list"]],
                       "points": {"x": atlas["declarations"]["x"],
                                  "y": atlas["declarations"]["y"],
                                  "cluster": atlas["declarations"]["cluster"]}}}
    (root / "data" / "atlas-summary.json").write_text(json.dumps(s))

    def fetch(url, limit=100_000_000, headers=None):
        if url.startswith(MAPPED) and (root / url[len(MAPPED):]).is_file():
            return (root / url[len(MAPPED):]).read_bytes()
        raise OSError(f"offline: {url}")
    monkeypatch.setattr(claims, "fetch", fetch)
    monkeypatch.setattr(claims, "alignment", lambda repo, commit: None)
    return root


def mapped_paper():
    return {"id": "curated:toy-map", "title": "A Toy Paper <b>with</b> a map",
            "authors": ["A synthetic example"], "listing": "curated",
            "links": {"pdf": "https://paper.example/toy-map.pdf"},
            "formalisations": [{"repository": "example/toy-map", "commit": "9" * 40,
                                "stated_by": {"source": "curated"},
                                "audits": [{"url": MAPPED, "author": "A. Author"}]}]}


def edit(root, rel, change):
    f = root / rel
    doc = json.loads(f.read_text())
    change(doc)
    f.write_text(json.dumps(doc))


def test_a_summary_is_read_from_its_audit_and_checked(summarised):
    got = claims.audits_for(mapped_paper(), log=lambda m: None)["example/toy-map"]
    assert got["state"] == "loaded"
    s = got["summary"]
    assert s["state"] == "loaded" and s["url"] == MAPPED + "data/atlas-summary.json"
    assert s["summary"]["counts"]["declarations"] == 30


@pytest.mark.parametrize("change, state, detail", [
    (lambda r: edit(r, "data/atlas-summary.json", lambda s: s.update(release="r-other")),
     "incompatible", "another release"),
    (lambda r: edit(r, "data/atlas-summary.json",
                    lambda s: s["project"].update(commit="0" * 40)),
     "incompatible", "another project commit"),
    (lambda r: edit(r, "data/atlas-summary.json",
                    lambda s: s["project"].update(repository="someone/else")),
     "incompatible", "another repository"),
    (lambda r: edit(r, "data/atlas-summary.json", lambda s: s["counts"].update(declarations=31)),
     "incompatible", "other declarations or dependencies"),
    (lambda r: edit(r, "data/atlas-summary.json",
                    lambda s: s["thumbnail"]["points"]["cluster"].__setitem__(0, 99)),
     "incompatible", "thumbnail"),
    (lambda r: edit(r, "data/atlas-summary.json", lambda s: s.update(counts="many")),
     "unreadable", "not valid at counts"),
    (lambda r: edit(r, "data/atlas-summary.json", lambda s: s.update(schema="other@1")),
     "unsupported", "format is not"),
    (lambda r: (r / "data" / "atlas-summary.json").unlink(), "unavailable", "could not be read"),
])
def test_a_summary_that_fails_lists_its_project_without_a_map(summarised, change, state, detail):
    change(summarised)
    p = mapped_paper()
    got = claims.audits_for(p, log=lambda m: None)
    assert got["example/toy-map"]["state"] == "loaded"
    s = got["example/toy-map"]["summary"]
    assert s["state"] == state and detail in s["detail"] and "summary" not in s
    build.label_audits(p, got)
    [r] = sky.index([p], {p["id"]: got})["projects"]
    assert r["state"] == "listed" and r["detail"].startswith(f"Its map's summary is {state}")


def test_an_audit_whose_descriptor_names_no_summary_is_listed_without_a_map(summarised):
    edit(summarised, "audit.json", lambda d: d["map"].pop("summary"))
    p = mapped_paper()
    got = claims.audits_for(p, log=lambda m: None)
    assert "summary" not in got["example/toy-map"]
    build.label_audits(p, got)
    [r] = sky.index([p], {p["id"]: got})["projects"]
    assert r["state"] == "listed"


# -- the page -----------------------------------------------------------------------------------

def test_the_page_is_the_index_as_a_table_and_cards(tmp_path, monkeypatch, summarised):
    ps, loaded = fixture("example")
    doc = sky.index(ps, loaded)
    page = sky.body(doc)
    assert page.count('<tr data-project=') == 4
    assert page.count('data-state="listed"') == 2  # the row and the card of toy-unmapped
    # Each row links its project's card; each card its paper's page, repository and map.
    p = by_id(doc)["example/toy-paper"]
    assert f'<a href="#{sky.anchor(p)}">toy-paper</a>' in page
    assert f'id="{sky.anchor(p)}"' in page
    assert '<a href="/papers/toy-paper/"><em>A Toy Paper on Even and Triangular Numbers</em></a>' \
        in page
    assert (f'<a href="https://github.com/example/toy-paper/tree/{p["commit"]}">'
            'example/toy-paper</a>') in page
    assert f'<a href="{html.escape(p["map"])}">Open its map</a>' in page
    base = by_id(doc)["example/toy-base"]
    assert (f'Builds on: <a href="#{sky.anchor(base)}">toy-base</a> (3 declarations, 7 uses)'
            in page)
    assert "Built on by: <a href=\"#p-example-toy-paper\">toy-paper</a> (uses 3 of its" in page
    assert "Listed without a map: No audit of it is published." in page
    assert "nothing is counted across audits, and no status is shown" in page


def test_the_sky_is_written_only_when_a_summary_was_read(tmp_path, monkeypatch, summarised):
    p = mapped_paper()
    prepare.prepare(registry(tmp_path, p), tmp_path / "snapshot", None, log=lambda m: None)
    no_network(monkeypatch)
    build.build(tmp_path / "out", reader(tmp_path), tmp_path / "snapshot")
    page = (tmp_path / "out" / "sky" / "index.html").read_text()
    doc = json.loads((tmp_path / "out" / "sky" / "index.json").read_text())
    [r] = doc["projects"]
    assert r["state"] == "mapped" and r["counts"]["declarations"] == 30
    # Strings from the registry and the summary are shown as text.
    assert "A Toy Paper &lt;b&gt;with&lt;/b&gt; a map" in page and "<b>with</b>" not in page
    label = next(c["label"] for c in r["thumbnail"]["clusters"] if "<img" in c["label"])
    assert label not in page  # thumbnails are data for the drawing, not text on the page
    # The paper pages carry none of the summary.
    data = (tmp_path / "out" / "papers" / "toy-map" / "data" / "index.json").read_text()
    assert "atlas-summary" not in data and "thumbnail" not in data
    # Without a summary, no sky.
    edit(summarised, "audit.json", lambda d: d["map"].pop("summary"))
    monkeypatch.undo()
    root = summarised

    def fetch(url, limit=100_000_000, headers=None):
        if url.startswith(MAPPED) and (root / url[len(MAPPED):]).is_file():
            return (root / url[len(MAPPED):]).read_bytes()
        raise OSError(f"offline: {url}")
    monkeypatch.setattr(claims, "fetch", fetch)
    monkeypatch.setattr(claims, "alignment", lambda repo, commit: None)
    prepare.prepare(registry(tmp_path / "b", p), tmp_path / "b" / "snapshot", None,
                    log=lambda m: None)
    no_network(monkeypatch)
    build.build(tmp_path / "b" / "out", reader(tmp_path / "b"), tmp_path / "b" / "snapshot")
    assert not (tmp_path / "b" / "out" / "sky").exists()


def test_the_registry_today_writes_no_sky():
    ps = papers.load(ROOT / "registry")
    assert not any(r["state"] == "mapped" for r in sky.index(ps, {})["projects"])


# -- for the browser test ----------------------------------------------------------------------

def browser_site(out: Path) -> None:
    """The sky of #77's example, as `tests/site.test.mjs` opens it: `out/sky/` with the site's
    stylesheet beside it."""
    ps, loaded = fixture("example")
    for p in ps:
        build.label_audits(p, loaded.get(p["id"], {}))
    shutil.copytree(ROOT / "site" / "assets", out / "assets")
    sky.write(out, ps, loaded)
