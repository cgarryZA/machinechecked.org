"""The summary of an audit's map, as the sky reads it (cgarryZA/MachineChecked#859).

ASSUMED SHAPE. MachineChecked does not write the summary yet. Everything this site assumes about
it is in this module: its schema (`SCHEMA`, `ASSUMED`), where the audit's descriptor names it
(`map.summary`), and what of it the sky keeps (`read`). When the tool publishes its schema, this
module changes and nothing else does.

The summary, as #859 describes it, is a few kilobytes beside the atlas document:

    {"schema": "machinechecked/atlas-summary@1",
     "release": "<the map's release>",
     "project": {"name", "title", "repository", "commit"},
     "atlas": "data/atlas.json",
     "counts": {"declarations", "dependencies", "clusters"},
     "main_results": ["<declaration name>", …],
     "builds_on": [{"library", "repository", "commit", "declarations", "uses"}, …],
     "mathlib": {"commit", "areas": [{"area", "declarations", "uses"}, …]},
     "thumbnail": {"rule", "clusters": [{"label", "family"}, …],
                   "points": {"x": […], "y": […], "cluster": […]}}}

`builds_on` is every library the project requires that is not Mathlib; `mathlib.areas` the
directories under `Mathlib/` of the Mathlib declarations it uses, each counted once for the
project; the thumbnail a few hundred of its declarations by a fixed rule, with their places in
the map's own coordinates and their clusters.

The site reads the summary as untrusted data from the audit's own host, checks it against the
schema and against the audit it belongs to (the same release, project commit and repository,
the map its descriptor lists, and the descriptor's counts), and keeps it whole. A summary that
cannot be read or fails a check is reported with why, and its project is listed without a map.
"""

from __future__ import annotations

import json

SCHEMA = "machinechecked/atlas-summary@1"
# The descriptor's entry for the map names the summary here (`audit.json`: `map.summary`).
DESCRIPTOR_KEY = "summary"
LIMIT = 2_000_000
MAX_POINTS = 2000

_count = {"type": "integer", "minimum": 0}
_text = {"type": "string", "maxLength": 1000}
_name = {"type": "string", "minLength": 1, "maxLength": 1000}
ASSUMED = {
    "type": "object",
    "required": ["schema", "release", "project", "atlas", "counts", "main_results", "builds_on",
                 "mathlib", "thumbnail"],
    "properties": {
        "schema": {"const": SCHEMA},
        "release": _name,
        "project": {"type": "object", "required": ["name", "repository", "commit"],
                    "properties": {"name": _name, "title": {"type": ["string", "null"],
                                                            "maxLength": 1000},
                                   "repository": {"type": ["string", "null"], "maxLength": 200},
                                   "commit": {"type": ["string", "null"],
                                              "pattern": "^[0-9a-f]{40}$"}}},
        "atlas": _name,
        "counts": {"type": "object", "required": ["declarations", "dependencies", "clusters"],
                   "properties": {k: _count for k in ("declarations", "dependencies",
                                                      "clusters")}},
        "main_results": {"type": "array", "maxItems": 100, "items": _name},
        "builds_on": {"type": "array", "maxItems": 200, "items": {
            "type": "object", "required": ["library", "declarations", "uses"],
            "properties": {"library": _name,
                           "repository": {"type": ["string", "null"], "maxLength": 200},
                           "commit": {"type": ["string", "null"], "maxLength": 100},
                           "declarations": _count, "uses": _count}}},
        "mathlib": {"type": "object", "required": ["areas"], "properties": {
            "commit": {"type": ["string", "null"], "maxLength": 100},
            "areas": {"type": "array", "maxItems": 200, "items": {
                "type": "object", "required": ["area", "declarations", "uses"],
                "properties": {"area": _name, "declarations": _count, "uses": _count}}}}},
        "thumbnail": {"type": "object", "required": ["clusters", "points"], "properties": {
            "rule": _text,
            "clusters": {"type": "array", "maxItems": 500, "items": {
                "type": "object", "required": ["label"],
                "properties": {"label": _text, "family": _count}}},
            "points": {"type": "object", "required": ["x", "y", "cluster"], "properties": {
                k: {"type": "array", "maxItems": MAX_POINTS,
                    "items": {"type": "number"} if k != "cluster" else _count}
                for k in ("x", "y", "cluster")}}}},
    },
}


def _differs(s: dict, entry: dict, loaded: dict, repository: str) -> str | None:
    project = s["project"]
    if s["release"] != loaded.get("release"):
        return "The summary names another release than its audit."
    if project.get("commit") != loaded.get("commit"):
        return "The summary names another project commit than its audit."
    repo = project.get("repository")
    if repo is not None and repo.lower() != repository.lower():
        return "The summary names another repository than its audit."
    if s["atlas"] != entry.get("data"):
        return "The summary names another map than its audit's descriptor."
    if any(s["counts"][k] != entry.get(k) for k in ("declarations", "dependencies")):
        return "The summary counts other declarations or dependencies than its audit's descriptor."
    pts = s["thumbnail"]["points"]
    if not len(pts["x"]) == len(pts["y"]) == len(pts["cluster"]) or \
            any(c >= len(s["thumbnail"]["clusters"]) for c in pts["cluster"]):
        return "The summary's thumbnail does not hold together."
    return None


def read(descriptor: bytes | None, loaded: dict, repository: str, fetch) -> dict | None:
    """The summary of a loaded audit's map (`loaded`, as `load_published_audit` returned it, of
    the listing's `repository`), from the descriptor that load read: None when the descriptor
    names none; else its `state` (`loaded`, or why not, with `detail`), its `url`, and, loaded,
    the summary itself (`summary`). `fetch(url, limit)` reads it from the audit's host."""
    from prooflens.published import relative_url
    try:
        d = json.loads(descriptor) if descriptor is not None else None
    except ValueError:
        d = None
    entry = d.get("map") if isinstance(d, dict) else None
    if not isinstance(entry, dict) or DESCRIPTOR_KEY not in entry:
        return None
    if not isinstance(entry[DESCRIPTOR_KEY], str):
        return {"state": "unreadable", "detail": "The descriptor names its map's summary oddly."}
    rec = {"url": relative_url(loaded["url"].rstrip("/") + "/", entry[DESCRIPTOR_KEY])}
    try:
        s = json.loads(fetch(rec["url"], LIMIT))
    except OSError as e:
        return {**rec, "state": "unavailable", "detail": f"The summary could not be read ({e})."}
    except ValueError as e:
        return {**rec, "state": "unreadable", "detail": f"The summary is not readable data ({e})."}
    if not isinstance(s, dict) or s.get("schema") != SCHEMA:
        return {**rec, "state": "unsupported",
                "detail": f"The summary's format is not {SCHEMA}, which this site reads."}
    import jsonschema
    try:
        jsonschema.validate(s, ASSUMED)
    except jsonschema.ValidationError as e:
        return {**rec, "state": "unreadable", "detail": "The summary is not valid at "
                + ("/".join(map(str, e.absolute_path)) or "its top level") + "."}
    differs = _differs(s, entry, loaded, repository)
    if differs:
        return {**rec, "state": "incompatible", "detail": differs}
    return {**rec, "state": "loaded", "summary": s}
