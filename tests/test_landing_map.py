"""The landing page's picture of a map (`scripts/landing.py`): the section is written while the
registry lists the audit `site/map-preview.json` names, its four pictures exist and what they
show is recorded; it names the picture's repository, commit and audit and links to that map.
Removing the audit from the registry removes the section.

The pictures here are stand-ins (bytes, not images): these tests check the page, not a picture."""

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import landing  # noqa: E402
import papers  # noqa: E402

AUDIT = "https://audit.example/toy-map/mapped/"
MADE = {"release": "r-15ceffdcc8fa", "commit": "b" * 40, "repository": "example/toy-map",
        "project": "toy-paper", "layout": "atlas-layout@3", "tool": "0.0.0",
        "declarations": 5400, "dependencies": 29000,
        "main_results": "the proofs of the clauses of the formal claims whose status is accepted"}


def registry(audit: str | None = AUDIT, title: str = "A Toy Paper") -> list[dict]:
    audits = [{"url": audit, "author": "A. Author"}] if audit else []
    return [{"id": "curated:toy-map", "title": title, "authors": ["A synthetic example"],
             "listing": "curated", "links": {},
             "formalisations": [{"repository": "example/toy-map", "commit": "9" * 40,
                                 "stated_by": {"source": "curated"}, "audits": audits}]}]


def site(tmp_path: Path, made: dict | None = MADE, images: bool = True) -> Path:
    out = tmp_path / "site"
    shutil.copytree(ROOT / "site", out)
    cfg = json.loads((out / landing.CONFIG).read_text())
    cfg.update(paper="curated:toy-map", repository="example/toy-map", audit=AUDIT, made=made)
    (out / landing.CONFIG).write_text(json.dumps(cfg))
    for name in cfg["images"].values():
        (out / name).unlink(missing_ok=True)
        if images:
            (out / name).write_bytes(b"stand-in")
    return out


def test_the_committed_configuration_names_a_listed_audit_and_no_pictures_yet():
    cfg = json.loads((ROOT / "site" / landing.CONFIG).read_text())
    ps = papers.load(ROOT / "registry")
    found = landing.listed(ps, cfg)
    assert found, "map-preview.json names an audit the registry lists"
    p, audit = found
    assert p["id"] == "arxiv:2608.23203" and audit["url"] == cfg["audit"]
    assert set(cfg["images"]) == set(landing.IMAGES)
    # Until its pictures are made from the published map, the landing page has no section.
    if cfg["made"] is None:
        assert landing.section(ROOT / "site", ps) == ""
    else:
        assert all((ROOT / "site" / n).is_file() for n in cfg["images"].values())
        assert landing.section(ROOT / "site", ps)


def test_the_section_names_the_picture_and_opens_its_map(tmp_path):
    out = site(tmp_path)
    shown = landing.section(out, registry())
    view = f"/read/?audit={AUDIT.replace(':', '%3A').replace('/', '%2F')}#/r/{MADE['release']}/map"
    assert shown.count(f'href="{view}"') == 2
    assert f'<a href="https://github.com/example/toy-map/tree/{"b" * 40}">example/toy-map</a>' \
        in shown
    assert f"at commit <code>{'b' * 12}</code>" in shown
    assert "A. Author's audit of" in shown and '<a href="/papers/toy-map/"><em>A Toy Paper' in shown
    assert "5,400 declarations, 29,000 dependencies" in shown
    assert "starred, the proofs of the clauses of the formal claims whose status is accepted" \
        in shown
    assert "not\n      a verdict on the formalisation" in shown
    for name, media in (("preview-map-mobile-dark.webp", "(max-width: 700px) and "
                         "(prefers-color-scheme: dark)"),
                        ("preview-map-mobile-light.webp", "(max-width: 700px)"),
                        ("preview-map-dark.webp", "(prefers-color-scheme: dark)")):
        assert f'srcset="{name}" width=' in shown and f'media="{media}"' in shown
    assert 'src="preview-map-light.webp" width="1360" height="620"' in shown
    assert "dead" not in shown.lower()


def test_the_landing_page_carries_the_section_only_while_the_registry_lists_the_audit(tmp_path):
    for ps, expected in ((registry(), 1), (registry(audit=None), 0),
                         (registry(audit="https://audit.example/elsewhere/"), 0), ([], 0)):
        out = site(tmp_path / str(len(list(tmp_path.iterdir()))))
        landing.write(out, ps)
        page = (out / "index.html").read_text()
        assert landing.MARKER not in page
        assert page.count('class="map-preview"') == expected


def test_no_section_without_its_pictures_or_their_facts(tmp_path):
    assert landing.section(site(tmp_path / "a", images=False), registry()) == ""
    assert landing.section(site(tmp_path / "b", made=None), registry()) == ""
    out = site(tmp_path / "c")
    (out / "preview-map-mobile-dark.webp").unlink()
    assert landing.section(out, registry()) == ""


def test_the_sections_strings_are_escaped(tmp_path):
    out = site(tmp_path, made={**MADE, "main_results": "<b>bold</b>"})
    shown = landing.section(out, registry(title="Sums <i>and</i> & more"))
    assert "<b>bold</b>" not in shown and "&lt;b&gt;bold&lt;/b&gt;" in shown
    assert "Sums &lt;i&gt;and&lt;/i&gt; &amp; more" in shown
