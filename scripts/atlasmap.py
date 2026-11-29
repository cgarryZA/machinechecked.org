"""The map of a formalisation a listed audit publishes, on its paper's page.

MachineChecked's export can carry a map of the formalisation (`machinechecked/atlas@1`,
`data/atlas.json`): every declaration of the Lean project and what each one's Lean term mentions.
The audit's descriptor (`audit.json`) lists it under `map`, with its number of declarations and
of dependencies. The site reads that entry from the descriptor its load of the audit read
(`claims.audits_for`), reads the map document it names from the audit's own host, checks that
the document names the same release, project commit and repository as its audit and the counts
its descriptor lists, and shows the descriptor's counts as they are, with a link that opens the
map in the reader and a link to the document itself. It computes nothing from the counts. The
map is not evidence about the paper: it shows what the Lean uses, not what the paper says.

An audit whose descriptor lists no map has no map line. A map that cannot be shown says why:
`unsupported` (a format this site's MachineChecked does not read), `incompatible` (it names
another release, commit or repository than its audit, or other counts than its descriptor),
`unreadable` (not valid data) or `unavailable` (its document could not be read).
"""

from __future__ import annotations

import functools
import json
from urllib.parse import quote

SCHEMA = "machinechecked/atlas@1"
OUTSIDE = "machinechecked/atlas-outside@1"
# The largest map document the site reads (a split map's first file is smaller than this).
LIMIT = 100_000_000


@functools.cache
def support() -> dict | None:
    """The schemas the installed MachineChecked validates a map with: the map document's
    (`atlas`) and the descriptor's entry for it (the `map` property of `audit`); None when the
    package does not read `SCHEMA`."""
    try:
        from prooflens.schemas import schema
        doc, audit = schema("atlas"), schema("audit")
    except (ImportError, OSError, ValueError):
        return None
    entry = (audit.get("properties") or {}).get("map")
    if ((doc.get("properties") or {}).get("schema") or {}).get("const") != SCHEMA or not entry:
        return None
    return {"doc": doc, "entry": entry}


def _invalid(value, schema: dict) -> str | None:
    import jsonschema
    try:
        jsonschema.validate(value, schema)
    except jsonschema.ValidationError as e:
        return "/".join(map(str, e.absolute_path)) or "its top level"
    return None


def _differs(doc: dict, entry: dict, loaded: dict, repository: str) -> str | None:
    """How the map document differs from its audit (`loaded`, of the listing's `repository`) or
    from its descriptor's entry, or None."""
    project = doc.get("project") if isinstance(doc.get("project"), dict) else {}
    if doc.get("release") != loaded.get("release"):
        return "The map names another release than its audit."
    if project.get("commit") != loaded.get("commit"):
        return "The map names another project commit than its audit."
    repo = project.get("repository")
    if repo is not None and (not isinstance(repo, str) or repo.lower() != repository.lower()):
        return "The map names another repository than its audit."
    counts = doc.get("counts") if isinstance(doc.get("counts"), dict) else {}
    if any(counts.get(k) != entry[k] for k in ("declarations", "dependencies")):
        return "The map counts other declarations or dependencies than its audit's descriptor."
    if doc.get("text") != entry.get("text"):
        return "The map names another Lean text than its audit's descriptor."
    return None


def read(descriptor: bytes | None, index: bytes | None, loaded: dict, repository: str,
         fetch) -> dict | None:
    """The map of a loaded audit (`loaded`, as `load_published_audit` returned it, of the
    listing's `repository`), from the bytes of the descriptor and index that load read: None
    when the descriptor lists no map; else its `state` (`loaded`, or why it is not shown, with
    `detail`), where it was read (`descriptor`, `url`, `text`), and, loaded, the counts and pins
    as the descriptor and the document give them, with where each count came from (`sources`).
    `fetch(url, limit)` reads the map document from the audit's host."""
    from prooflens.published import relative_url
    try:
        d = json.loads(descriptor) if descriptor is not None else None
    except ValueError:
        d = None
    if not isinstance(d, dict) or "map" not in d:
        return None
    base = loaded["url"].rstrip("/") + "/"
    rec = {"descriptor": base + "audit.json"}
    entry = d["map"]
    known = support()
    if known is None:
        from summary import installed
        return {**rec, "state": "unsupported",
                "detail": f"MachineChecked {installed()}, which builds this site, does not read "
                          f"{SCHEMA}."}
    where = _invalid(entry, known["entry"])
    if where:
        return {**rec, "state": "unreadable",
                "detail": f"The descriptor's map entry is not valid at {where}."}
    rec["url"] = relative_url(base, entry["data"])
    if entry.get("text"):
        rec["text"] = relative_url(base, entry["text"])
    if entry.get("release") != loaded.get("release"):
        return {**rec, "state": "incompatible",
                "detail": "The map names another release than its audit."}
    try:
        idx = json.loads(index) if index is not None else {}
    except ValueError:
        idx = {}
    if not isinstance(idx, dict) or idx.get("atlas") != entry["data"]:
        return {**rec, "state": "incompatible",
                "detail": "The audit's data does not name the map its descriptor lists."}
    try:
        doc = json.loads(fetch(rec["url"], LIMIT))
    except OSError as e:
        return {**rec, "state": "unavailable", "detail": f"The map could not be read ({e})."}
    except ValueError as e:
        return {**rec, "state": "unreadable", "detail": f"The map is not readable data ({e})."}
    if not isinstance(doc, dict):
        return {**rec, "state": "unreadable", "detail": "The map is not a JSON object."}
    rec["schema"] = doc.get("schema") if isinstance(doc.get("schema"), str) else None
    if doc.get("schema") != SCHEMA:
        return {**rec, "state": "unsupported",
                "detail": f"The map's format is not {SCHEMA}, which this site reads."}
    differs = _differs(doc, entry, loaded, repository)
    if differs:
        return {**rec, "state": "incompatible", "detail": differs}
    where = _invalid(doc, known["doc"])
    if where:
        return {**rec, "state": "unreadable", "detail": f"The map is not valid at {where}."}
    got = {**rec, "state": "loaded", "release": doc["release"],
           "commit": doc["project"]["commit"], "repository": doc["project"].get("repository"),
           "layout": entry["layout"], "form": doc.get("form"),
           "declarations": entry["declarations"], "dependencies": entry["dependencies"],
           "sources": {"declarations": rec["descriptor"] + "#map.declarations",
                       "dependencies": rec["descriptor"] + "#map.dependencies",
                       "checked": rec["url"] + "#counts"}}
    part = outside(doc, idx, base, fetch)
    if part:
        got["outside"] = part
    return got


# -- what the map's project builds on -----------------------------------------------------------

@functools.cache
def outside_schema() -> dict | None:
    """The schema the installed MachineChecked validates a map's outside part with; None when it
    does not read `OUTSIDE`."""
    try:
        from prooflens.schemas import schema
        doc = schema("atlas-outside")
    except (ImportError, OSError, ValueError):
        return None
    return doc if ((doc.get("properties") or {}).get("schema") or {}).get("const") == OUTSIDE \
        else None


def outside(doc: dict, idx: dict, base: str, fetch) -> dict | None:
    """The outside part of a checked map (`doc`, of the audit at `base` whose index is `idx`):
    what its project uses of other libraries, with the neighbouring libraries whose maps are
    published (`machinechecked/atlas-outside@1`). None when neither the map nor the index names
    one; else its `state` (`loaded`, or why not, with `detail`), its `url`, and, loaded, each
    neighbour as the part names it (`library`, `atlas`, `package`, `url`, `commit`,
    `declarations`). The part must be the one the map names, of the map's release; the
    neighbours' maps themselves are not read here."""
    from prooflens.published import relative_url
    named, listed = doc.get("outside"), idx.get("atlas_outside")
    if named is None and listed is None:
        why = idx.get("atlas_outside_unavailable")
        return {"state": "unavailable", "detail": str(why)} if isinstance(why, str) else None
    if named != listed or not isinstance(named, str):
        return {"state": "incompatible",
                "detail": "The map and its audit's data name different outside parts."}
    rec = {"url": relative_url(base, named)}
    try:
        part = json.loads(fetch(rec["url"], LIMIT))
    except OSError as e:
        return {**rec, "state": "unavailable",
                "detail": f"The outside part could not be read ({e})."}
    except ValueError as e:
        return {**rec, "state": "unreadable",
                "detail": f"The outside part is not readable data ({e})."}
    if not isinstance(part, dict) or part.get("schema") != OUTSIDE:
        return {**rec, "state": "unsupported",
                "detail": f"The outside part's format is not {OUTSIDE}, which this site reads."}
    if part.get("release") != doc.get("release"):
        return {**rec, "state": "incompatible",
                "detail": "The outside part names another release than its map."}
    known = outside_schema()
    if known is None:
        from summary import installed
        return {**rec, "state": "unsupported",
                "detail": f"MachineChecked {installed()}, which builds this site, does not read "
                          f"{OUTSIDE}."}
    where = _invalid(part, known)
    if where:
        return {**rec, "state": "unreadable",
                "detail": f"The outside part is not valid at {where}."}
    keys = ("library", "atlas", "package", "url", "commit", "declarations")
    return {**rec, "state": "loaded", "release": part["release"], "scope": part["scope"],
            "neighbours": [{k: nb.get(k) for k in keys} for nb in part["neighbours"]]}


def neighbour_maps(ps: list[dict]) -> dict:
    """Each checked map of a registered audit, by its address: the paper, the audit's address,
    author and repository, and the map's release and commit. A neighbour's address that is one
    of these is a registered audit's map."""
    out = {}
    for p in ps:
        for f in p.get("formalisations", []):
            for a in f.get("audits", []):
                m = a.get("map") if isinstance(a.get("map"), dict) else {}
                if m.get("state") == "loaded" and m.get("url"):
                    out[m["url"]] = {"paper": p["id"], "title": p["title"], "audit": a["url"],
                                     "author": a.get("author"), "repository": f["repository"],
                                     "release": m["release"], "commit": m["commit"],
                                     "version_id": a.get("version_id")}
    return out


def related(ps: list[dict]) -> list[list[tuple[dict, dict, dict]]]:
    """The sets of registered audits whose checked maps name one another as neighbours (a
    neighbour's address is another registered audit's map), each a list of (paper, listing,
    audit) in the registry's order; sets of one are left out."""
    maps = neighbour_maps(ps)
    audits = [(p, f, a) for p in ps for f in p.get("formalisations", [])
              for a in f.get("audits", [])
              if ((a.get("map") or {}).get("state") == "loaded")]
    key = {a["map"]["url"]: n for n, (_, _, a) in enumerate(audits)}
    parent = list(range(len(audits)))

    def find(n):
        while parent[n] != n:
            parent[n] = parent[parent[n]]
            n = parent[n]
        return n
    for n, (_, _, a) in enumerate(audits):
        part = a["map"].get("outside") or {}
        for nb in part.get("neighbours") or [] if part.get("state") == "loaded" else []:
            if nb.get("atlas") in maps:
                parent[find(n)] = find(key[nb["atlas"]])
    groups = {}
    for n in range(len(audits)):
        groups.setdefault(find(n), []).append(audits[n])
    return [g for g in groups.values() if len(g) > 1]


# -- on the paper's page ------------------------------------------------------------------------

def e(s) -> str:
    import html
    return html.escape(str(s), quote=True)


def view_url(reader: str, release: str) -> str:
    """The reader (`reader`, the address that opens the audit) on the audit's Map view."""
    return f"{reader}#/r/{quote(release, safe='')}/map"


def plural(n: int, one: str, many: str) -> str:
    return f"{n:,} {one if n == 1 else many}"


def html(rec: dict | None, reader: str, author: str | None = None) -> str:
    """The map on one audit's line of the paper's page (`reader` opens that audit, by
    `author`): nothing when the audit lists no map; why, when it cannot be shown; else the
    descriptor's counts, linked to the Map view, and a link to the map document itself, so that
    an agent can read its measures without a browser, with where they were read."""
    if not rec:
        return ""
    if rec.get("state") != "loaded":
        return (f'<br><span class="small muted">Map {e(rec.get("state"))}: '
                f'{e(rec.get("detail") or "")}</span>')
    counts = (f'{plural(rec["declarations"], "declaration", "declarations")}, '
              f'{plural(rec["dependencies"], "dependency", "dependencies")}')
    source = [f"the map of {e(author)}'s audit" if author else "the audit's map",
              f'of <code>{e(rec["repository"])}</code>' if rec.get("repository") else "",
              f'at commit <code>{e(str(rec["commit"])[:12])}</code>,',
              f'release <code>{e(rec["release"])}</code>']
    # The map document is linked only when it was checked against its audit.
    return ('\n<div class="map small"><p><a href="' + e(view_url(reader, rec["release"]))
            + f'">Map: {e(counts)}</a> · <a href="{e(rec["url"])}" type="application/json" '
            f'data-map-data>map data (<code>{e(SCHEMA)}</code>)</a>.</p>'
            '<p class="muted">What each declaration\'s Lean uses, as the audit records it; '
            'not evidence about the paper.</p>'
            + builds_on(rec.get("outside"), reader, rec["release"], author)
            + ('<p data-related><a href="/maps/">Maps of related formalisations</a></p>'
               if rec.get("related") else "")
            + f'<details><summary>Source</summary>Counts from <a href="{e(rec["descriptor"])}">'
            f'its descriptor</a>, checked against {" ".join(s for s in source if s)}.'
            '</details></div>')


def with_url(reader: str, release: str, libraries: list[dict]) -> str:
    """The reader on the audit's Map view with the maps of `libraries` (neighbours) shown beside
    it, each at the release of its map where the site knows it (`<library>@<release>`)."""
    return view_url(reader, release) + "?with=" + ",".join(
        quote(n["library"], safe="") + (f"@{quote(n['release'], safe='')}"
                                        if isinstance(n.get("release"), str) else "")
        for n in libraries)


def builds_on(part: dict | None, reader: str, release: str, author: str | None) -> str:
    """What the map's project builds on whose maps are published, as the audit's outside part
    names them: a link that opens the map with them, and each neighbour as the part gives it,
    with the registered audit of its map when the registry lists one; why, when the part cannot
    be read. Nothing when the map names no outside part, or no neighbour."""
    if not part:
        return ""
    if part.get("state") != "loaded":
        return (f'<p class="muted" data-outside-state="{e(part.get("state"))}">What it builds on '
                f'is not shown ({e(part.get("state"))}): {e(part.get("detail") or "")}</p>')
    nbs = [nb for nb in part.get("neighbours") or [] if isinstance(nb.get("library"), str)]
    if not nbs:
        return ""
    names = [nb["library"] for nb in nbs]
    rows = []
    for nb in nbs:
        pinned = (f'; this project was built against commit <code>{e(str(nb["commit"])[:12])}'
                  f'</code>' + (f' of <code>{e(nb["url"])}</code>' if nb.get("url") else "")
                  if nb.get("commit") else "; the revision this project was built against is "
                  "not recorded")
        uses = (f'; it uses {plural(nb["declarations"], "declaration", "declarations")} of it'
                if isinstance(nb.get("declarations"), int) else "")
        reg = nb.get("registered")
        listed = (f' Listed here: <a href="/papers/{e(reg["slug"])}/">{e(reg["title"])}</a>, '
                  f'{e(reg["author"])}\'s audit of <code>{e(reg["repository"])}</code> at commit '
                  f'<code>{e(str(reg["commit"])[:12])}</code>, release <code>{e(reg["release"])}'
                  '</code>.' if reg else "")
        # The address is the audit's data: linked only when it is an https address.
        at = nb.get("atlas") if isinstance(nb.get("atlas"), str) else ""
        where = (f'<a href="{e(at)}" type="application/json">as this audit names it</a>'
                 if at.startswith("https://") else f'as this audit names it, at <code>{e(at)}</code>')
        rows.append(f'<li data-neighbour="{e(nb["library"])}"><strong>{e(nb["library"])}</strong>: '
                    f'its map {where}{pinned}{uses}.{listed}</li>')
    whose = f"{e(author)}'s audit" if author else "the audit"
    return (f'<p data-builds-on><a href="{e(with_url(reader, release, nbs))}">With what it '
            f'builds on: {e(", ".join(names))}</a>.</p>'
            f'<ul class="neighbours">{"".join(rows)}</ul>'
            f'<p class="muted">The libraries {whose} names; each map is its own audit\'s, and '
            'nothing is counted across them.</p>')


# -- across the registry ------------------------------------------------------------------------

def annotate(ps: list[dict]) -> list[list[tuple[dict, dict, dict]]]:
    """Give each neighbour a registered audit's map names the registered audit whose map it is
    (`registered`), and mark the maps of audits in a set of related maps (`related`);
    return the sets (`related`)."""
    import papers
    maps = neighbour_maps(ps)
    for p in ps:
        for f in p.get("formalisations", []):
            for a in f.get("audits", []):
                part = (a.get("map") or {}).get("outside") or {}
                for nb in part.get("neighbours") or [] if part.get("state") == "loaded" else []:
                    reg = maps.get(nb.get("atlas"))
                    if reg:
                        nb["registered"] = {**reg, "slug": papers.slug(reg["paper"])}
                        # The release of the library's map, from that audit's checked map.
                        nb["release"] = reg["release"]
                        nb["sources"] = {"release": nb["atlas"] + "#release"}
    sets = related(ps)
    for group in sets:
        for _, _, a in group:
            a["map"]["related"] = True
    return sets


def collection(sets: list[list[tuple[dict, dict, dict]]]) -> str:
    """The body of `/maps/`: each set of related maps, each map with its paper, its audit's
    author, repository, commit and release, a link that opens it, and one that opens it with what
    it builds on. Each map stays its own audit's: nothing is counted across them."""
    import papers
    parts = ['<main class="paper">', '<h1>Maps of related formalisations</h1>',
             '<p class="small muted">Formalisations whose maps name one another as libraries they '
             'build on. Each map is its own audit\'s, with its own repository, commit and release; '
             'nothing is counted across them. A map shows what each declaration\'s Lean uses; it is '
             'not evidence about the papers.</p>']
    for k, group in enumerate(sets, 1):
        parts.append(f'<section class="card" id="set-{k}"><h2>Set {k}</h2><ul class="audits">')
        for p, f, a in group:
            m, reader = a["map"], papers.reader_url(a["url"])
            part = m.get("outside") or {}
            nbs = [nb for nb in part.get("neighbours") or []
                   if part.get("state") == "loaded" and isinstance(nb.get("library"), str)]
            link = (f' · <a href="{e(with_url(reader, m["release"], nbs))}">with what it builds '
                    f'on: {e(", ".join(n["library"] for n in nbs))}</a>' if nbs else "")
            parts.append(
                f'<li data-map="{e(m["url"])}"><a href="/papers/{e(papers.slug(p["id"]))}/">'
                f'<em>{e(p["title"])}</em></a>: {e(a.get("author") or "its author")}\'s audit of '
                f'<code>{e(f["repository"])}</code> at commit <code>{e(str(m["commit"])[:12])}'
                f'</code>, release <code>{e(m["release"])}</code>. '
                f'<a href="{e(view_url(reader, m["release"]))}">Open its map</a>{link}.</li>')
        parts.append("</ul></section>")
    parts.append("</main>")
    return "\n".join(parts)
