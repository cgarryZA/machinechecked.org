"""Make the sky's fixtures (`tests/fixtures/sky/`): synthetic registry entries, each with the
summary of its audit's map in the shape `scripts/sky_summary.py` assumes (cgarryZA/MachineChecked
#859 is not written by the tool yet; when it is, these fixtures are made from its export).

    example.json  the four projects of #77's example: `toy-base`; `toy-paper`, which builds on it;
                  `toy-other`, unrelated, using an area of Mathlib `toy-paper` uses; and
                  `toy-unmapped`, listed with no map
    twenty.json   twenty synthetic projects, some building on others, using areas of Mathlib,
                  and one more (`extra`) that builds on none of them, for the stability test

Each entry is `{"paper": <registry entry>, "summary": <summary or null>}`. Everything is made
from a fixed seed, so running this again gives the same files. Nothing of a real project is in
them.

    python3 tests/fixtures/make_sky_summaries.py
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

OUT = Path(__file__).resolve().parent / "sky"
AREAS = ["Algebra", "Analysis", "Combinatorics", "MeasureTheory", "NumberTheory", "Order",
         "Probability", "Topology"]


def sha(*parts) -> str:
    return hashlib.sha1("\0".join(map(str, parts)).encode()).hexdigest()


def thumbnail(rng: random.Random, n: int, clusters: list[str]) -> dict:
    pts = {"x": [], "y": [], "cluster": []}
    for _ in range(n):
        c = rng.randrange(len(clusters))
        pts["x"].append(round(rng.gauss(3 * c, 1.0), 2))
        pts["y"].append(round(rng.gauss(0, 1.0), 2))
        pts["cluster"].append(c)
    return {"rule": "every declaration, there being fewer than the limit" if n < 300 else
            "the 300 declarations most depended on",
            "clusters": [{"label": l, "family": k} for k, l in enumerate(clusters)],
            "points": pts}


def entry(name: str, title: str, *, builds_on=(), areas=(), n=40, mapped=True, seed=0) -> dict:
    rng = random.Random(f"{name}:{seed}")
    repo = f"example/{name}"
    commit = sha("commit", name)
    url = f"https://audit.example/{name}/"
    paper = {"id": f"curated:{name}", "title": title, "authors": ["A synthetic example"],
             "listing": "curated", "links": {"pdf": f"https://paper.example/{name}.pdf"},
             "formalisations": [{"repository": repo, "commit": commit,
                                 "stated_by": {"source": "curated"},
                                 "audits": [{"url": url, "author": "A. Author"}] if mapped
                                 else []}]}
    if not mapped:
        return {"paper": paper, "summary": None}
    clusters = [f"{name.title().replace('-', '')} · {w}" for w in ("Basic", "Main", "Lemmas")]
    summary = {
        "schema": "machinechecked/atlas-summary@1", "release": f"r-{sha('release', name)[:12]}",
        "project": {"name": name, "title": title, "repository": repo, "commit": commit},
        "atlas": "data/atlas.json",
        "counts": {"declarations": n, "dependencies": 2 * n, "clusters": len(clusters)},
        "main_results": [f"{name.title().replace('-', '')}.main"],
        "builds_on": [{"library": b.title().replace("-", ""), "repository": f"example/{b}",
                       "commit": sha("commit", b), "declarations": d, "uses": u}
                      for b, d, u in builds_on],
        "mathlib": {"commit": sha("mathlib"), "areas": [
            {"area": a, "declarations": d, "uses": u} for a, d, u in areas]},
        "thumbnail": thumbnail(rng, min(n, 300), clusters)}
    return {"paper": paper, "summary": summary}


def example() -> list[dict]:
    return [
        entry("toy-base", "A Toy Base Library", areas=[("Order", 12, 30)], n=42),
        entry("toy-paper", "A Toy Paper on Even and Triangular Numbers",
              builds_on=[("toy-base", 3, 7)], areas=[("Order", 12, 30), ("Algebra", 5, 9)], n=30),
        entry("toy-other", "Another Toy Paper", areas=[("Order", 4, 6)], n=25),
        entry("toy-unmapped", "A Toy Paper Without a Map", mapped=False),
    ]


def twenty() -> list[dict]:
    rng = random.Random("twenty")
    out = []
    for k in range(20):
        name = f"proj-{k:02d}"
        bases = [(f"proj-{j:02d}", rng.randint(1, 20), rng.randint(1, 60))
                 for j in sorted(rng.sample(range(k), min(k, rng.choice([0, 0, 1, 2]))))]
        areas = [(a, rng.randint(1, 50), rng.randint(1, 200))
                 for a in sorted(rng.sample(AREAS, rng.randint(0, 3)))]
        out.append(entry(name, f"Synthetic Paper {k}", builds_on=bases, areas=areas,
                         n=rng.randint(20, 400), seed=k))
    out.append(entry("extra", "One More Synthetic Paper",
                     areas=[("Order", 3, 5), ("Topology", 2, 4)], n=50))
    return out


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for name, entries in (("example", example()), ("twenty", twenty())):
        (OUT / f"{name}.json").write_text(json.dumps(entries, indent=1, sort_keys=True) + "\n",
                                          encoding="utf-8")
        print(f"{OUT / name}.json: {len(entries)} projects")


if __name__ == "__main__":
    main()
