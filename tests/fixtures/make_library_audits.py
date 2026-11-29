"""Make the fixtures of maps shown with what they build on (`tests/fixtures/library-audit/`) with
MachineChecked's own export, from two synthetic projects.

`toy-base` is a small Lean library, `ToyBase`, with a one-page paper and no claims. It is
committed twice to a fresh repository whose `origin` is `https://github.com/example/toy-base`:
at its first commit it has `ToyBase.old_bound`; its second commit removes that declaration.

`toy-ladder` is MachineChecked's synthetic toy paper (`examples/toy-paper` of the MachineChecked
checkout whose engine runs this script) with one synthetic module, `Toy.OnBase`, whose
declarations use `ToyBase`'s. Its Lake project requires `toy-base` at the first commit (from
`https://example.org/toy-base.git`, which Git is told to read from the local repository), and
its configuration names `ToyBase` as a neighbour whose map is published at `BASE_MAP`, so its
map has an outside part. It is committed to a repository whose `origin` is
`https://github.com/example/toy-ladder`.

Each is built and exported (`machinechecked export --data-only`):

    ladder/       the toy paper's audit: its map names ToyBase, built against the first commit
    base-built/   the base library's audit at the first commit, the revision the paper was built on
    base/         the base library's audit at the second commit, which lacks `old_bound`: a map of
                  another revision than the one the paper was built against

Nothing is changed by hand. The descriptors name the public papers by their addresses
(`LADDER_PAPER`, `BASE_PAPER`). Run with the engine of the MachineChecked release the site pins
(elan and TeX Live needed):

    PYTHONPATH=<MachineChecked>/engine/python python3 tests/fixtures/make_library_audits.py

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

OUT = Path(__file__).resolve().parent / "library-audit"
BASE_REPOSITORY, LADDER_REPOSITORY = "example/toy-base", "example/toy-ladder"
BASE_GIT = "https://example.org/toy-base.git"
BASE_AUDIT = "https://audit.example/toy-base/"
BASE_MAP = BASE_AUDIT + "data/atlas.json"
BASE_PAPER = "https://paper.example/toy-base.pdf"
LADDER_PAPER = "https://paper.example/toy-ladder.pdf"
AUTHORS = {"base": "B. Author", "ladder": "A. Author"}
EPOCH = 1767225600
DATE = "2026-01-01T00:00:00+00:00"
TOOLCHAIN = "leanprover/lean4:v4.32.0\n"

BASE_LEAN = '''/-!
# A toy base library

Small facts about doubling, for a synthetic formalisation that builds on them.
-/

namespace ToyBase

/-- Twice a natural number. -/
def double (n : Nat) : Nat := n + n

/-- Doubling distributes over addition. -/
theorem double_add (a b : Nat) : double (a + b) = double a + double b := by
  unfold double; omega

/-- A number is at most its double. -/
theorem le_double (n : Nat) : n ≤ double n := by
  unfold double; omega

/-- Adding keeps a bound. -/
theorem add_le {a b c : Nat} (h : a ≤ b) : a ≤ b + c := by omega

/-- The double of a sum bounds each summand. -/
theorem le_double_add (a b : Nat) : a ≤ double (a + b) := by
  have := le_double (a + b); omega
%OLD%
/-- A lemma nothing in the toy paper uses. -/
theorem unused_lemma (n : Nat) : double n = 2 * n := by
  unfold double; omega

end ToyBase
'''

OLD_BOUND = '''
/-- A bound the second commit removes. -/
theorem old_bound (a b : Nat) : a ≤ double a + b := by
  have := le_double a; omega
'''

BASE_TEX = r'''\documentclass[11pt]{article}
\title{A Toy Base Library}
\author{A synthetic example}
\date{}
\begin{document}
\maketitle
A synthetic library of facts about doubling, which a toy paper's formalisation builds on.
It states no numbered result.
\end{document}
'''

BASE_TOML = f'''# A synthetic library with a one-page paper and no claims.
[project]
name = "toy-base"
author = "{AUTHORS['base']}"
lean_root = "lean"
modules = ["ToyBase"]
scope_roots = ["ToyBase"]
spec_prefix = "ToyBase.PaperSpec"
accept_prefix = "ToyBase.Acceptance"
allowed_axioms = ["propext", "Classical.choice", "Quot.sound"]
inventory = "claims.json"

[[paper]]
id = "B"
title = "A Toy Base Library"
source = {{ path = "paper" }}
root = "base.tex"
published = "{BASE_PAPER}"
publish = {{ pdf = true, source_text = true, lean = true, reviews = true }}
'''

ON_BASE = '''import ToyBase

/-!
# The toy paper's facts that rest on the base library
-/

namespace Toy.OnBase

/-- A sum is at most the double of the sum of it and anything. -/
theorem sum_le (a b c : Nat) : a + b ≤ ToyBase.double (a + b + c) := by
  have := ToyBase.le_double_add (a + b) c; omega

/-- A bound read from the base library's old lemma. -/
theorem bound_one (a : Nat) : a ≤ ToyBase.double a + 1 := ToyBase.old_bound a 1

/-- Another use of the old lemma. -/
theorem bound_two (a : Nat) : a ≤ ToyBase.double a + 2 := ToyBase.old_bound a 2

/-- Doubling twice, by the base library's distributivity. -/
theorem double_twice (a : Nat) : ToyBase.double (a + a) = ToyBase.double a + ToyBase.double a :=
  ToyBase.double_add a a

/-- A bound kept under addition. -/
theorem kept (a b c : Nat) (h : a ≤ b) : a ≤ b + c := ToyBase.add_le h

end Toy.OnBase
'''


def run(cmd: list[str], cwd: Path, **env) -> str:
    r = subprocess.run(cmd, cwd=cwd, env={**os.environ, **env}, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"{' '.join(cmd)} failed in {cwd}:\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip()


WHO = dict(GIT_AUTHOR_NAME="A. Author", GIT_AUTHOR_EMAIL="author@example.org",
           GIT_COMMITTER_NAME="A. Author", GIT_COMMITTER_EMAIL="author@example.org",
           GIT_AUTHOR_DATE=DATE, GIT_COMMITTER_DATE=DATE)


def commit(work: Path, message: str) -> str:
    for p in [work, *work.rglob("*")]:
        if ".git" not in p.parts and ".lake" not in p.parts:
            os.utime(p, (EPOCH, EPOCH))
    run(["git", "add", "-A"], work)
    run(["git", "-c", "commit.gpgsign=false", "commit", "-q", "-m", message], work, **WHO)
    return run(["git", "rev-parse", "HEAD"], work)


def repository(work: Path, origin: str) -> None:
    (work / ".gitignore").write_text(".lake/\n.prooflens/\n.machinechecked/\n", encoding="utf-8")
    run(["git", "init", "-q", "-b", "main"], work)
    run(["git", "remote", "add", "origin", f"https://github.com/{origin}"], work)


def base_project(work: Path) -> tuple[str, str]:
    """The base library at `work`, committed with `old_bound` and then without; its commits."""
    (work / "lean" / "ToyBase").mkdir(parents=True)
    (work / "paper").mkdir()
    (work / "paper" / "base.tex").write_text(BASE_TEX, encoding="utf-8")
    (work / "claims.json").write_text('{"note": "A synthetic library: no claims.", "claims": []}\n',
                                      encoding="utf-8")
    (work / "machinechecked.toml").write_text(BASE_TOML, encoding="utf-8")
    lean = work / "lean"
    (lean / "lean-toolchain").write_text(TOOLCHAIN, encoding="utf-8")
    (lean / "lakefile.toml").write_text('name = "toybase"\ndefaultTargets = ["ToyBase"]\n\n'
                                        '[[lean_lib]]\nname = "ToyBase"\n', encoding="utf-8")
    (lean / "ToyBase.lean").write_text("import ToyBase.Basic\n", encoding="utf-8")
    basic = lean / "ToyBase" / "Basic.lean"
    basic.write_text(BASE_LEAN.replace("%OLD%", OLD_BOUND), encoding="utf-8")
    repository(work, BASE_REPOSITORY)
    run(["lake", "update"], lean)  # its manifest, committed with it
    first = commit(work, "A toy base library")
    basic.write_text(BASE_LEAN.replace("%OLD%", ""), encoding="utf-8")
    second = commit(work, "Remove old_bound")
    return first, second


def ladder_project(src: Path, work: Path, base_commit: str) -> None:
    """The toy paper at `work`, building on the base library at `base_commit`."""
    shutil.copytree(src, work, ignore=shutil.ignore_patterns(".lake", ".prooflens",
                                                              ".machinechecked"))
    lean = work / "lean"
    (lean / "Toy" / "OnBase.lean").write_text(ON_BASE, encoding="utf-8")
    root = lean / "Toy.lean"
    root.write_text(root.read_text(encoding="utf-8") + "import Toy.OnBase\n", encoding="utf-8")
    lake = lean / "lakefile.toml"
    lake.write_text(lake.read_text(encoding="utf-8") + f'\n[[require]]\nname = "toybase"\n'
                    f'git = "{BASE_GIT}"\nrev = "{base_commit}"\nsubDir = "lean"\n',
                    encoding="utf-8")
    cfg = work / "machinechecked.toml"
    text = cfg.read_text(encoding="utf-8")
    text = re.sub(r'(?m)^author = .*$', f'author = "{AUTHORS["ladder"]}"', text)
    text = re.sub(r'(?m)^issues = .*\n', "", text)
    text = re.sub(r'(?m)^site_url = .*\n', "", text)
    text = text.replace('root = "toy.tex"\n',
                        f'root = "toy.tex"\npublished = "{LADDER_PAPER}"\n', 1)
    cfg.write_text(text + f'\n[[atlas.neighbours]]\nlibrary = "ToyBase"\natlas = "{BASE_MAP}"\n',
                   encoding="utf-8")
    repository(work, LADDER_REPOSITORY)


def export(work: Path, out: Path) -> None:
    shutil.rmtree(out, ignore_errors=True)
    run([sys.executable, "-m", "prooflens", "export", "--data-only", "--out", str(out)], work)


def main() -> None:
    import prooflens
    src = Path(prooflens.__file__).resolve().parents[3] / "examples" / "toy-paper"
    if not src.is_dir():
        sys.exit(f"{src}: no toy example; run with the engine of a MachineChecked checkout")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        base = tmp / "toy-base"
        first, second = base_project(base)
        # Lake fetches the base library from its public address; Git reads it from here.
        git = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{base}.insteadOf",
               "GIT_CONFIG_VALUE_0": BASE_GIT}
        ladder = tmp / "toy-ladder"
        ladder_project(src, ladder, first)
        run(["lake", "update"], ladder / "lean", **git)
        run(["lake", "build"], ladder / "lean", **git)
        commit(ladder, "A synthetic project on a base library")
        run([sys.executable, "-m", "prooflens", "build"], ladder)
        export(ladder, OUT / "ladder")
        for name, rev in (("base-built", first), ("base", second)):
            run(["git", "checkout", "-q", rev], base)
            run(["lake", "build"], base / "lean")
            run([sys.executable, "-m", "prooflens", "build"], base)
            export(base, OUT / name)
    for name in ("ladder", "base-built", "base"):
        d = json.loads((OUT / name / "audit.json").read_text(encoding="utf-8"))
        idx = json.loads((OUT / name / "data" / "index.json").read_text(encoding="utf-8"))
        print(f"{name}: release {d['release']}, commit {d['formalisation']['commit'][:12]}, "
              f"map {d.get('map', {}).get('declarations')}, outside {idx.get('atlas_outside')}"
              f" {idx.get('atlas_outside_unavailable') or ''}")


if __name__ == "__main__":
    main()
