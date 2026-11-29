"""The sky: every formalisation the registry lists, on one chart (machinechecked.org#77).

From the registry and each listed audit's map summary (`sky_summary.read`, read with the audit
when the site builds), the site writes a small index, `/sky/index.json`
(`machinechecked.org/sky@1`), and a page, `/sky/`, holding the same index as a table and a card
per project. One record per formalisation the registry lists: its name, the paper it
formalises, its repository and commit, its audit and map, its size and main results, what it
builds on and what is built on it with the counts its own summary gives, the areas of Mathlib it
uses, a thumbnail of a few hundred of its declarations, and its place on the chart. A
formalisation whose audit has no map, or whose summary cannot be read, is listed without one,
with why.

Places are computed here, deterministically, from the index alone:

- Mathlib's areas sit on a ring, each at an angle fixed by its name, so that an area keeps its
  place whatever else is listed.
- A project sits towards the areas it uses, weighted by its uses; a project that builds on a
  listed project sits beside that one instead (bases are placed first).
- Two projects are never closer than `SPACING`: a project whose place is taken goes to the first
  free place of a fixed spiral around it, in a fixed order (bases first, then by repository).
  So adding a project moves another only when it takes that one's place, and then by at most
  the spiral's reach (`MOVE_BOUND`, which the tests check).

The site shows the counts as each summary gives them and adds nothing across audits; the sky
shows no status.
"""

from __future__ import annotations

import hashlib
import html as _html
import json
import math
from urllib.parse import quote

SCHEMA = "machinechecked.org/sky@1"
RING = 100.0          # the radius of the ring of Mathlib's areas
CORE = 30.0           # the radius projects that use no area of Mathlib are spread over
TOWARDS = 0.7         # how far towards its areas a project sits (1: on them)
SPACING = 8.0         # the least distance between two projects
BESIDE = 1.5 * SPACING  # how far from a project it builds on a project sits
STEPS = 400           # the spiral's places: place k is SPACING * sqrt(k) / 2 from where it would sit
# How far adding one project that builds on none of the others may move any other: a project it
# displaces moves to the next free place, which may displace another in turn. The tests check
# it on a fixture of twenty, for an added project at every one and every two areas of Mathlib
# there and in the core.
MOVE_BOUND = 4 * SPACING


def _unit(*parts: str) -> float:
    """A number in [0, 1) fixed by `parts`."""
    h = hashlib.sha256("\0".join(parts).encode()).digest()
    return int.from_bytes(h[:8], "big") / 2 ** 64


def area_place(area: str) -> tuple[float, float]:
    a = 2 * math.pi * _unit("area", area)
    return RING * math.cos(a), RING * math.sin(a)


def _round(v: float) -> float:
    return round(v, 2)


# -- the projects -------------------------------------------------------------------------------

def projects(ps: list[dict], loaded: dict) -> list[dict]:
    """One record per formalisation the registry lists (`ps`, labelled by `build.label_audits`),
    keyed by repository, with its audits as loaded (`loaded`: per paper, as `claims.audits_for`
    keys them, each with its map's `summary` when it has one); a repository listed for several
    papers is one project with each paper."""
    import papers
    out: dict[str, dict] = {}
    for p in ps:
        for f in p.get("formalisations", []):
            key = f["repository"].lower()
            rec = out.get(key)
            paper = {"id": p["id"], "title": p["title"], "page": f"/papers/{papers.slug(p['id'])}/"}
            if rec:
                rec["papers"].append(paper)
            else:
                rec = out[key] = {"id": key, "repository": f["repository"],
                                  "commit": f["commit"], "papers": [paper], "state": "listed",
                                  "detail": "No audit of it is published."}
            if rec["state"] == "mapped":
                continue
            for n, a in enumerate(f.get("audits", []), 1):
                got = (loaded.get(p["id"]) or {}).get(f["repository"] if n == 1
                                                      else f"{f['repository']}@{n}") or {}
                s = got.get("summary") if isinstance(got.get("summary"), dict) else None
                if s and s.get("state") == "loaded":
                    rec.update(_mapped(s["summary"], s["url"], a, paper))
                    break
                rec["detail"] = _why_not(a, s)
    return sorted(out.values(), key=lambda r: r["id"])


def _why_not(a: dict, s: dict | None) -> str:
    if a.get("state") in ("unavailable", "incompatible"):
        return f"Its audit did not load: {a.get('detail') or a['state']}."
    if s:
        return f"Its map's summary is {s['state']}: {s.get('detail') or ''}".strip()
    m = a.get("map") if isinstance(a.get("map"), dict) else None
    if not m:
        return "Its audit publishes no map."
    if m.get("state") != "loaded":
        return f"Its map is {m['state']}: {m.get('detail') or ''}".strip()
    return "Its audit publishes no summary of its map."


def _mapped(s: dict, url: str, a: dict, paper: dict) -> dict:
    import papers
    reader = papers.reader_url(a["url"])
    return {"state": "mapped", "detail": None, "name": s["project"]["name"],
            "title": s["project"].get("title"), "commit": s["project"]["commit"],
            "release": s["release"], "audit": a["url"], "author": a.get("author"),
            "map": f"{reader}#/r/{quote(s['release'], safe='')}/map",
            "summary": url, "counts": s["counts"], "main_results": s["main_results"],
            "builds_on": [dict(b) for b in s["builds_on"]],
            "mathlib": s["mathlib"], "thumbnail": s["thumbnail"], "papers": [paper]}


def relate(recs: list[dict]) -> None:
    """Join what each project builds on to the listed project of that repository (`project`),
    and give each project what is built on it (`built_on_by`), with the counts the using
    project's summary gives."""
    by_repo = {r["repository"].lower(): r for r in recs}
    for r in recs:
        r.setdefault("built_on_by", [])
    for r in recs:
        for b in r.get("builds_on") or []:
            base = by_repo.get(str(b.get("repository") or "").lower())
            b["project"] = base["id"] if base and base is not r else None
            if b["project"]:
                base["built_on_by"].append({"project": r["id"], "library": b["library"],
                                            "declarations": b["declarations"],
                                            "uses": b["uses"]})


# -- places -------------------------------------------------------------------------------------

def _wanted(r: dict, placed: dict) -> tuple[float, float]:
    """Where a project would sit: beside the first listed project it builds on that is placed,
    else towards the areas of Mathlib it uses, else in the core by its name."""
    for b in r.get("builds_on") or []:
        if b.get("project") in placed:
            bx, by = placed[b["project"]]
            a = 2 * math.pi * _unit("beside", r["id"])
            return bx + BESIDE * math.cos(a), by + BESIDE * math.sin(a)
    areas = (r.get("mathlib") or {}).get("areas") or []
    weight = sum(x["uses"] for x in areas)
    if weight:
        x = sum(area_place(a["area"])[0] * a["uses"] for a in areas) / weight
        y = sum(area_place(a["area"])[1] * a["uses"] for a in areas) / weight
        return TOWARDS * x, TOWARDS * y
    a, d = 2 * math.pi * _unit("core", r["id"]), CORE * math.sqrt(_unit("radius", r["id"]))
    return d * math.cos(a), d * math.sin(a)


def _order(recs: list[dict]) -> list[dict]:
    """Bases before what builds on them, then by repository; a cycle is broken by repository."""
    by_id = {r["id"]: r for r in recs}
    done, out = set(), []

    def visit(r, path):
        if r["id"] in done or r["id"] in path:
            return
        for b in sorted(r.get("builds_on") or [], key=lambda b: str(b.get("project"))):
            if b.get("project") in by_id:
                visit(by_id[b["project"]], path | {r["id"]})
        done.add(r["id"])
        out.append(r)
    for r in sorted(recs, key=lambda r: r["id"]):
        visit(r, frozenset())
    return out


def place(recs: list[dict]) -> None:
    """Give each project its place (`x`, `y`)."""
    placed: dict[str, tuple[float, float]] = {}
    golden = math.pi * (3 - math.sqrt(5))
    for r in _order(recs):
        wx, wy = _wanted(r, placed)
        for k in range(STEPS + 1):
            d = SPACING * math.sqrt(k) / 2
            x, y = wx + d * math.cos(k * golden), wy + d * math.sin(k * golden)
            if all(math.hypot(x - px, y - py) >= SPACING for px, py in placed.values()):
                break
        placed[r["id"]] = (x, y)
        r["x"], r["y"] = _round(x), _round(y)


def areas(recs: list[dict]) -> list[dict]:
    """Mathlib's areas the listed projects use, each at its place on the ring, with the projects
    that use it and what each uses there, as each project's summary gives it."""
    out: dict[str, dict] = {}
    for r in recs:
        for a in (r.get("mathlib") or {}).get("areas") or []:
            x, y = area_place(a["area"])
            out.setdefault(a["area"], {"area": a["area"], "x": _round(x), "y": _round(y),
                                       "used_by": []})["used_by"].append(
                {"project": r["id"], "declarations": a["declarations"], "uses": a["uses"]})
    return [out[k] for k in sorted(out)]


def index(ps: list[dict], loaded: dict) -> dict:
    """The sky index of the registry `ps` (labelled), its audits as loaded (`loaded`)."""
    recs = projects(ps, loaded)
    relate(recs)
    place(recs)
    return {"schema": SCHEMA,
            "rule": "Each project as its own audit's map summary gives it; nothing is counted "
                    "across audits, and no status is shown.",
            "summary_schema": __import__("sky_summary").SCHEMA,
            "projects": recs, "areas": areas(recs)}


# -- the page -----------------------------------------------------------------------------------

def e(s) -> str:
    return _html.escape(str(s), quote=True)


def anchor(rec: dict) -> str:
    return "p-" + "".join(c if c.isalnum() else "-" for c in rec["id"])


def _n(v) -> str:
    return f"{v:,}" if isinstance(v, int) else "–"


def card(r: dict, by_id: dict) -> str:
    """A project's card: what it holds, its main results, what it builds on and what is built on
    it, the areas of Mathlib it uses, its repository at its commit, its paper's page and its
    map."""
    repo = (f'<a href="https://github.com/{e(r["repository"])}/tree/{e(r["commit"])}">'
            f'{e(r["repository"])}</a> at commit <code>{e(r["commit"][:12])}</code>')
    paper_links = " · ".join(f'<a href="{e(p["page"])}"><em>{e(p["title"])}</em></a>'
                             for p in r["papers"])
    head = f'<h2>{e(r.get("name") or r["repository"])}</h2>'
    if r["state"] != "mapped":
        return (f'<section class="card sky-card listed" id="{anchor(r)}" data-state="listed">'
                f'{head}<p>{repo}. Formalises {paper_links}.</p>'
                f'<p class="muted">Listed without a map: {e(r["detail"])}</p></section>')
    c = r["counts"]
    parts = [f'<section class="card sky-card" id="{anchor(r)}" data-state="mapped">', head,
             f'<p>{repo}; {e(r.get("author") or "its author")}\'s audit, release '
             f'<code>{e(r["release"])}</code>. Formalises {paper_links}.</p>',
             f'<p><a href="{e(r["map"])}">Open its map</a>: {_n(c["declarations"])} '
             f'declarations, {_n(c["dependencies"])} dependencies, {_n(c["clusters"])} '
             'clusters.</p>']
    if r["main_results"]:
        parts.append("<p>Main results: " + ", ".join(f"<code>{e(m)}</code>"
                                                     for m in r["main_results"]) + ".</p>")
    def other(pid, lib):
        o = by_id.get(pid)
        return (f'<a href="#{anchor(o)}">{e(o.get("name") or o["repository"])}</a>' if o
                else f"<code>{e(lib)}</code>")
    if r["builds_on"]:
        parts.append("<p>Builds on: " + "; ".join(
            f'{other(b.get("project"), b["library"])} ({_n(b["declarations"])} declarations, '
            f'{_n(b["uses"])} uses)' for b in r["builds_on"]) + ".</p>")
    if r.get("built_on_by"):
        parts.append("<p>Built on by: " + "; ".join(
            f'{other(b["project"], b["project"])} (uses {_n(b["declarations"])} of its '
            f'declarations, {_n(b["uses"])} times)' for b in r["built_on_by"]) + ".</p>")
    ml = r["mathlib"].get("areas") or []
    if ml:
        parts.append("<p>Mathlib" + (f' at <code>{e(str(r["mathlib"].get("commit"))[:12])}'
                                     '</code>' if r["mathlib"].get("commit") else "") + ": "
                     + "; ".join(f'{e(a["area"])} ({_n(a["declarations"])} declarations, '
                                 f'{_n(a["uses"])} uses)' for a in ml) + ".</p>")
    parts.append(f'<p class="small muted">From <a href="{e(r["summary"])}">its map\'s '
                 f'summary</a>.</p></section>')
    return "".join(parts)


def body(doc: dict) -> str:
    """The sky's page: the index as a table, each row linking its project's card, and the
    cards."""
    recs = doc["projects"]
    by_id = {r["id"]: r for r in recs}
    rows = []
    for r in recs:
        mapped = r["state"] == "mapped"
        c = r.get("counts") or {}
        rows.append(
            f'<tr data-project="{e(r["id"])}" data-state="{e(r["state"])}">'
            f'<th scope="row"><a href="#{anchor(r)}">{e(r.get("name") or r["repository"])}</a></th>'
            f'<td>{" · ".join(e(p["title"]) for p in r["papers"])}</td>'
            f'<td><code>{e(r["repository"])}</code></td>'
            f'<td class="num">{_n(c.get("declarations")) if mapped else "no map"}</td>'
            f'<td>{", ".join(e(other.get("name") or other["repository"]) for other in (by_id.get(b.get("project")) for b in r.get("builds_on") or []) if other) or "–"}</td>'
            f'<td>{", ".join(e(a["area"]) for a in (r.get("mathlib") or {}).get("areas") or []) or "–"}</td></tr>')
    mapped = sum(1 for r in recs if r["state"] == "mapped")
    return "\n".join([
        '<main class="paper sky">',
        '<h1>The sky of formalisations</h1>',
        f'<p class="small muted">Every formalisation this site lists: {len(recs)}, of which '
        f'{mapped} publish a map. Each is shown as its own audit\'s map summary gives it; nothing '
        'is counted across audits, and no status is shown. A map shows what each declaration\'s '
        'Lean uses; it is not evidence about a paper. The index is <a href="index.json" '
        'type="application/json">here</a>.</p>',
        '<div class="table-scroll"><table class="sky-table"><caption class="small muted">Formalisations listed</caption>',
        '<thead><tr><th scope="col">Project</th><th scope="col">Paper</th>'
        '<th scope="col">Repository</th><th scope="col">Declarations</th>'
        '<th scope="col">Builds on</th><th scope="col">Mathlib areas</th></tr></thead>',
        "<tbody>" + "".join(rows) + "</tbody></table></div>",
        *[card(r, by_id) for r in recs],
        "</main>"])


def write(out, ps: list[dict], loaded: dict) -> dict | None:
    """`/sky/index.json` and `/sky/index.html` under `out`, when at least one listed project
    publishes a readable map summary; None, and nothing written, otherwise."""
    import papers
    from build import ORIGIN
    doc = index(ps, loaded)
    if not any(r["state"] == "mapped" for r in doc["projects"]):
        return None
    d = out / "sky"
    d.mkdir(parents=True, exist_ok=True)
    (d / "index.json").write_text(json.dumps(doc, sort_keys=True, ensure_ascii=False),
                                  encoding="utf-8")
    (d / "index.html").write_text(papers.page(
        "The sky of formalisations — MachineChecked",
        "Every formalisation the site lists, with what it builds on and the areas of Mathlib it "
        "uses.", body(doc), f"{ORIGIN}/sky/", depth=1), encoding="utf-8")
    return doc
