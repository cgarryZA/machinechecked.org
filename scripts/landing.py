"""The landing page's picture of a map of a formalisation.

`site/map-preview.json` names the published audit whose map the landing page shows (`paper`,
`repository`, `audit`: its address as the registry lists it) and the four pictures of it
(`images`, in `site/`). `scripts/site_preview.mjs --map` makes the pictures with MachineChecked's
image command (the map's presentation view: the map and its caption, no controls) and records
what they show under `made`: the audit's release, the project's repository and commit, and the
counts and main results of the map.

The section is written into the landing page (`<!-- map-preview -->` in `site/index.html`) only
while the registry lists that audit, the pictures exist and `made` says what they show; otherwise
the marker is removed and the page has no section. The picture is named under it with its
repository, commit and audit, and links to that map in the reader.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from urllib.parse import quote

MARKER = "<!-- map-preview -->"
CONFIG = "map-preview.json"
IMAGES = ("dark", "light", "mobile-dark", "mobile-light")


def e(s) -> str:
    return html.escape(str(s), quote=True)


def listed(ps: list[dict], cfg: dict) -> tuple[dict, dict] | None:
    """The paper and the registry's entry for the audit `cfg` names, or None when the registry
    does not list it."""
    for p in ps:
        if p.get("id") != cfg.get("paper"):
            continue
        for f in p.get("formalisations", []):
            if f.get("repository", "").lower() != str(cfg.get("repository", "")).lower():
                continue
            for a in f.get("audits", []):
                if a.get("url", "").rstrip("/") == str(cfg.get("audit", "")).rstrip("/"):
                    return p, a
    return None


def section(site: Path, ps: list[dict]) -> str:
    """The section's HTML, or "" when the registry does not list the audit, a picture is missing
    or the pictures' facts are not recorded."""
    try:
        cfg = json.loads((site / CONFIG).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    found = listed(ps, cfg)
    made = cfg.get("made") if isinstance(cfg.get("made"), dict) else None
    images = cfg.get("images") or {}
    if not found or not made or not all(images.get(k) and (site / images[k]).is_file()
                                        for k in IMAGES):
        return ""
    import papers
    p, audit = found
    (dw, dh), (mw, mh) = cfg["sizes"]["desktop"], cfg["sizes"]["mobile"]
    view = f"/read/?audit={quote(cfg['audit'], safe='')}#/r/{quote(made['release'], safe='')}/map"
    repo, commit = made["repository"], made["commit"]
    rule = made.get("main_results")
    counts = (f"{made['declarations']:,} declarations, {made['dependencies']:,} dependencies")
    return f"""<section class="map-preview" aria-labelledby="map-preview-title">
    <h2 id="map-preview-title">The map of a formalisation</h2>
    <p class="small">Every declaration of a Lean project is a point and every use of one in another
      is a thread, with the main results starred. The map shows what the Lean rests on; it is not
      a verdict on the formalisation.</p>
    <figure class="preview">
      <a href="{e(view)}">
        <picture>
          <source srcset="{e(images['mobile-dark'])}" width="{mw}" height="{mh}" media="(max-width: 700px) and (prefers-color-scheme: dark)">
          <source srcset="{e(images['mobile-light'])}" width="{mw}" height="{mh}" media="(max-width: 700px)">
          <source srcset="{e(images['dark'])}" width="{dw}" height="{dh}" media="(prefers-color-scheme: dark)">
          <img src="{e(images['light'])}" width="{dw}" height="{dh}" alt="The map of {e(repo)}: {e(counts)}." loading="lazy">
        </picture>
      </a>
      <figcaption>The map of <a href="https://github.com/{e(repo)}/tree/{e(commit)}">{e(repo)}</a>
        at commit <code>{e(commit[:12])}</code>, from {e(audit.get('author') or 'its author')}'s audit of
        <a href="/papers/{e(papers.slug(p['id']))}/"><em>{e(p['title'])}</em></a>: {e(counts)}{f'; starred, {e(rule)}' if rule else ''}.</figcaption>
    </figure>
    <p class="small"><a href="{e(view)}">Open this map</a></p>
  </section>"""


def write(out: Path, ps: list[dict]) -> None:
    """The landing page at `out` with its map section, or without one (see `section`)."""
    page = out / "index.html"
    text = page.read_text(encoding="utf-8")
    page.write_text(text.replace(MARKER, section(out, ps)), encoding="utf-8")
