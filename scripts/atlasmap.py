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
    return {**rec, "state": "loaded", "release": doc["release"],
            "commit": doc["project"]["commit"], "repository": doc["project"].get("repository"),
            "layout": entry["layout"], "form": doc.get("form"),
            "declarations": entry["declarations"], "dependencies": entry["dependencies"],
            "sources": {"declarations": rec["descriptor"] + "#map.declarations",
                        "dependencies": rec["descriptor"] + "#map.dependencies",
                        "checked": rec["url"] + "#counts"}}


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
            f'<details><summary>Source</summary>Counts from <a href="{e(rec["descriptor"])}">'
            f'its descriptor</a>, checked against {" ".join(s for s in source if s)}.'
            '</details></div>')
