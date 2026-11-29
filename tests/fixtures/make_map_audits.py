"""Make the three map fixtures (`tests/fixtures/map-audit/`) with MachineChecked's own export.

The project is MachineChecked's synthetic toy paper (`examples/toy-paper` of the MachineChecked
checkout whose engine runs this script), with one synthetic module added (`Toy/Ladder.lean`,
below) so that its map has thirty declarations, and the map's clusters named in its
configuration, one of them by a label holding HTML. It is committed to a fresh Git repository
whose `origin` is `https://github.com/example/toy-map`, at a fixed date, then built and exported:

    mapped/        the export (`machinechecked export --data-only`): its descriptor lists the map
    no-map/        the same project exported with `publish.lean = false`, so with no map
    other-commit/  `mapped/` with one value changed by this script: the map document's
                   `project.commit` (`data/atlas.json`) names another commit than the audit

The descriptors name the public paper by its address (`published`), so that the site's curated
paper `curated:toy-map`, whose PDF is at `PAPER_URL`, matches them. Run it with the engine of the
MachineChecked release the site pins, or of a commit to test (elan and TeX Live needed):

    PYTHONPATH=<MachineChecked>/engine/python python3 tests/fixtures/make_map_audits.py

and commit the result. Nothing of a real project goes into these fixtures.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

OUT = Path(__file__).resolve().parent / "map-audit"
REPOSITORY = "example/toy-map"
PAPER_URL = "https://paper.example/toy-map.pdf"
AUTHOR = "A. Author"
OTHER_COMMIT = "0" * 40
# The cluster label that holds HTML: the reader and the site must show it as text.
HTML_LABEL = '<img src=x onerror="document.title=\'label ran\'"> Ladder'
# 2026-01-01, UTC: every file's date and the commit's, so the paper compiles the same way.
EPOCH = 1767225600

LADDER = '''/-!
# A ladder of synthetic lemmas

Fifteen small declarations, each resting on the one before, so that the map has thirty.
-/

namespace Toy.Ladder

/-- The rung function: `n` plus one. <script>document.title = "doc ran"</script> -/
def rung (n : Nat) : Nat := n + 1

''' + "\n".join(
    f"/-- Rung {k} lies above rung {k - 1}. -/\n"
    f"theorem step{k} (n : Nat) : n + {k - 1} < rung (n + {k - 1}) := "
    + ("Nat.lt_succ_self _" if k == 1 else
       f"by have := step{k - 1} n; simp only [rung] at *; omega") + "\n"
    for k in range(1, 15)) + '''
end Toy.Ladder
'''

CLUSTERS = f'''

[[atlas.clusters]]
label = {json.dumps(HTML_LABEL)}
prefixes = ["Toy.Ladder"]

[[atlas.clusters]]
label = "Statements"
prefixes = ["Toy.PaperSpec", "Toy.Defs"]

[[atlas.clusters]]
label = "Proofs"
prefixes = ["Toy.Acceptance"]
'''


def run(cmd: list[str], cwd: Path, **env) -> None:
    r = subprocess.run(cmd, cwd=cwd, env={**os.environ, **env}, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"{' '.join(cmd)} failed in {cwd}:\n{r.stdout}\n{r.stderr}")


def project(src: Path, work: Path) -> Path:
    """The synthetic project at `work`: the toy paper, the ladder and the named clusters,
    committed to a fresh repository at `EPOCH`."""
    shutil.copytree(src, work, ignore=shutil.ignore_patterns(".lake", ".prooflens",
                                                              ".machinechecked"))
    (work / "lean" / "Toy" / "Ladder.lean").write_text(LADDER, encoding="utf-8")
    root = work / "lean" / "Toy.lean"
    root.write_text(root.read_text(encoding="utf-8") + "import Toy.Ladder\n", encoding="utf-8")
    cfg = work / "machinechecked.toml"
    text = cfg.read_text(encoding="utf-8")
    text = re.sub(r'(?m)^author = .*$', f'author = {json.dumps(AUTHOR)}', text)
    text = re.sub(r'(?m)^issues = .*\n', "", text)
    text = re.sub(r'(?m)^site_url = .*\n', "", text)
    text = text.replace('root = "toy.tex"\n',
                        f'root = "toy.tex"\npublished = {json.dumps(PAPER_URL)}\n', 1)
    cfg.write_text(text + CLUSTERS, encoding="utf-8")
    (work / ".gitignore").write_text(".lake/\n.prooflens/\n.machinechecked/\n", encoding="utf-8")
    for p in [work, *work.rglob("*")]:
        os.utime(p, (EPOCH, EPOCH))
    date = "2026-01-01T00:00:00+00:00"
    who = dict(GIT_AUTHOR_NAME="A. Author", GIT_AUTHOR_EMAIL="author@example.org",
               GIT_COMMITTER_NAME="A. Author", GIT_COMMITTER_EMAIL="author@example.org",
               GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    run(["git", "init", "-q", "-b", "main"], work)
    run(["git", "remote", "add", "origin", f"https://github.com/{REPOSITORY}"], work)
    run(["git", "add", "-A"], work)
    run(["git", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "A synthetic project"],
        work, **who)
    return work


def export(work: Path, out: Path) -> None:
    shutil.rmtree(out, ignore_errors=True)
    run([sys.executable, "-m", "prooflens", "export", "--data-only", "--out", str(out)], work)


def main() -> None:
    import prooflens
    src = Path(prooflens.__file__).resolve().parents[3] / "examples" / "toy-paper"
    if not src.is_dir():
        sys.exit(f"{src}: no toy example; run with the engine of a MachineChecked checkout")
    with tempfile.TemporaryDirectory() as tmp:
        work = project(src, Path(tmp) / "toy-map")
        run(["lake", "build"], work / "lean")
        run([sys.executable, "-m", "prooflens", "build"], work)
        export(work, OUT / "mapped")
        doc = json.loads((OUT / "mapped" / "data" / "atlas.json").read_text(encoding="utf-8"))
        if doc["counts"]["declarations"] != 30:
            sys.exit(f"the map has {doc['counts']['declarations']} declarations, not 30")
        # The other commit: the one value this script changes.
        shutil.rmtree(OUT / "other-commit", ignore_errors=True)
        shutil.copytree(OUT / "mapped", OUT / "other-commit")
        doc["project"]["commit"] = OTHER_COMMIT
        (OUT / "other-commit" / "data" / "atlas.json").write_text(
            json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        # No map: the same project, its paper publishing no Lean.
        cfg = work / "machinechecked.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("lean = true", "lean = false"),
                       encoding="utf-8")
        run(["git", "-c", "commit.gpgsign=false", "commit", "-q", "-am", "Publish no Lean"],
            work, GIT_AUTHOR_NAME="A. Author", GIT_AUTHOR_EMAIL="author@example.org",
            GIT_COMMITTER_NAME="A. Author", GIT_COMMITTER_EMAIL="author@example.org",
            GIT_AUTHOR_DATE="2026-01-01T00:00:00+00:00",
            GIT_COMMITTER_DATE="2026-01-01T00:00:00+00:00")
        run([sys.executable, "-m", "prooflens", "build"], work)
        export(work, OUT / "no-map")
    for name in ("mapped", "no-map", "other-commit"):
        d = json.loads((OUT / name / "audit.json").read_text(encoding="utf-8"))
        print(f"{name}: release {d['release']}, commit {d['formalisation']['commit'][:12]}, "
              f"map {d.get('map', {}).get('declarations')}")


if __name__ == "__main__":
    main()
