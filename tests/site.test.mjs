// The built site in a browser, with the reader TOOL_VERSION pins: what a new reader must still
// open before it is deployed. Run after `python scripts/build.py --out _site --claims-cache …`:
//   node tests/site.test.mjs [_site]
// Needs the `playwright` package (`npm install --no-save playwright@1.56.1`); set CHROMIUM to a
// browser binary if Playwright has none.
//
// Cases: a paper with two formalisations (the selector, and one project's links at a time), a
// paper whose audits pin two versions (a page per version, the drop-down between them, and each
// claim's link to what it became in the other version), a paper whose one audit read another
// PDF than arXiv's (shown at the audited version), a paper with no audit, a paper page with a
// published audit (a synthetic export of the toy paper, tests/fixtures/paper-audit/, joined by
// the site's own build code), a paper whose audits export semantic summaries
// (tests/fixtures/semantic-audit/: each summary in the Formalisations dialog as exported, and
// each count's link to that audit's filtered Overview), audits with and without a map of their
// formalisation (tests/fixtures/map-audit/: the Map view from /read/ and from a paper's page, its
// code and data fetched only when it opens, every string of the map shown as text), and audits
// opened in the reader from their data: the toy audit as this version exports it is the demo's;
// an export frozen from an older version (tests/fixtures/) must keep opening.

import { chromium } from "playwright";
import http from "node:http";
import os from "node:os";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const site = path.resolve(process.argv[2] || "_site");
const fixtures = path.join(here, "fixtures");
const types = { ".html": "text/html", ".json": "application/json", ".js": "text/javascript",
  ".mjs": "text/javascript", ".css": "text/css", ".woff2": "font/woff2", ".svg": "image/svg+xml",
  ".pdf": "application/pdf", ".webp": "image/webp" };

// The two-project case is synthetic: the live registry may contain only single-project papers.
const synthetic = fs.mkdtempSync(path.join(os.tmpdir(), "mc-site-status-"));
const made = spawnSync(process.env.PYTHON || "python3", ["-c", `
import sys
from pathlib import Path
from prooflens.paper import write_paper_site
write_paper_site(Path(sys.argv[1]), {
    "id": "synthetic:two-projects", "title": "Synthetic project selection", "authors": [], "links": {},
    "formalisations": [{"repository": "synthetic/alpha", "commit": "a" * 40},
                       {"repository": "synthetic/beta", "commit": "b" * 40}]},
    [], None, None, Path(sys.argv[2]))
`, synthetic, path.join(site, "read")], { encoding: "utf8" });
if (made.status !== 0) throw new Error(made.stderr);

// The site, frozen audit fixtures, and generated test data are served from separate roots.
const audited_site = fs.mkdtempSync(path.join(os.tmpdir(), "mc-site-audited-"));
const server = http.createServer((req, res) => {
  let url = decodeURIComponent(req.url.split("?")[0]);
  const base = url.startsWith("/synthetic/") ? synthetic : url.startsWith("/fixtures/") ? fixtures
    : url.startsWith("/audited/") ? audited_site : site;
  if (base === synthetic) url = url.slice("/synthetic".length);
  if (base === fixtures) url = url.slice("/fixtures".length);
  if (base === audited_site) url = url.slice("/audited".length);
  let p = path.join(base, url);
  if (fs.existsSync(p) && fs.statSync(p).isDirectory()) p = path.join(p, "index.html");
  if (!p.startsWith(base) || !fs.existsSync(p)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "content-type": types[path.extname(p)] || "application/octet-stream",
    "access-control-allow-origin": "*" });
  fs.createReadStream(p).pipe(res);
}).listen(0);
const origin = `http://127.0.0.1:${server.address().port}`;

// A paper page with a published audit, built by the site's own code (scripts/build.py) from the
// synthetic audit fixture, as a build fetches it; the displayed PDF is the audited one.
const toyPdf = `${origin}/fixtures/paper-audit/toy/data/papers/T.pdf`;
const built = spawnSync(process.env.PYTHON || "python3", ["-c", `
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[4])
import build, claims, papers
out, fixture, pdf = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
def fetch(url, limit=100_000_000, headers=None):
    if url.startswith("https://audit.example/toy/"):
        return (fixture / url[len("https://audit.example/toy/"):]).read_bytes()
    if url == "https://paper.example/toy.pdf":
        return (fixture / "data" / "papers" / "T.pdf").read_bytes()
    raise OSError("offline")
claims.fetch, claims.alignment, claims.view_pdf = fetch, lambda r, c: None, lambda p: pdf
p = {"id": "curated:toy-paper", "title": "A Toy Paper on Even and Triangular Numbers",
     "authors": ["A. Author"], "listing": "curated", "links": {"pdf": "https://paper.example/toy.pdf"},
     "formalisations": [{"repository": "cgarryZA/MachineChecked", "commit": "9" * 40,
                         "stated_by": {"source": "curated"},
                         "audits": [{"url": "https://audit.example/toy/", "author": "A. Author"}]}]}
(out / "cache").mkdir()
found = claims.claims_for(p, out / "cache", log=lambda m: None)
index = build.write_paper(out, p, found, claims.audits_for(p, log=lambda m: None))
assert index["audits"]["cgarryZA/MachineChecked"]["state"] == "loaded", index["audits"]
papers.write(out, [p], Path(sys.argv[5]).read_text(encoding="utf-8"))
`, audited_site, path.join(fixtures, "paper-audit", "toy"), toyPdf, path.join(here, "..", "scripts"),
  path.join(site, "read", "index.html")], { encoding: "utf8" });
if (built.status !== 0) throw new Error(built.stderr);
const toyIndex = JSON.parse(fs.readFileSync(path.join(audited_site, "papers", "toy-paper", "data", "index.json")));

// A paper whose two audits pin different versions (arXiv v1 and the latest manuscript, which
// changes one statement and replaces a remark), built by the site's own code from the synthetic
// audit fixture made to pin each (tests/test_paper_versions.py), and served at the root of its
// own origin: version pages are addressed from the site's root.
const versioned_site = fs.mkdtempSync(path.join(os.tmpdir(), "mc-site-versions-"));
const versionedBuild = spawnSync(process.env.PYTHON || "python3", ["-c", `
import sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[2]); sys.path.insert(0, sys.argv[3])
import build, claims, prepare
import test_paper_versions as t
from test_snapshot import registry
out, reader = Path(sys.argv[1]), Path(sys.argv[4])
work = Path(tempfile.mkdtemp())
roots = {t.V1_URL: t.write_version_fixture(work / "v1", t.V1),
         t.LATEST_URL: t.revise(t.write_version_fixture(work / "latest", t.MANUSCRIPT))}
pdf = (t.AUDIT / "data" / "papers" / "T.pdf").read_bytes()
def fetch(url, limit=100_000_000, headers=None):
    for base, root in roots.items():
        if url.startswith(base) and (root / url[len(base):]).is_file():
            return (root / url[len(base):]).read_bytes()
    if url.startswith("https://export.arxiv.org/pdf/2601.00001"):
        return pdf
    raise OSError("offline")
claims.fetch, claims.alignment = fetch, lambda r, c: None
prepare.prepare(registry(work, t.entry(t.TWO)), work / "snapshot", work / "cache", log=lambda m: None)
build.build(out, reader, work / "snapshot")
`, versioned_site, path.join(here, "..", "scripts"), here, path.join(site, "read")], { encoding: "utf8" });
if (versionedBuild.status !== 0) throw new Error(versionedBuild.stderr);
const versionedServer = http.createServer((req, res) => {
  let p = path.join(versioned_site, decodeURIComponent(req.url.split("?")[0]));
  if (fs.existsSync(p) && fs.statSync(p).isDirectory()) p = path.join(p, "index.html");
  if (!p.startsWith(versioned_site) || !fs.existsSync(p)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "content-type": types[path.extname(p)] || "application/octet-stream" });
  fs.createReadStream(p).pipe(res);
}).listen(0);
const versionedOrigin = `http://127.0.0.1:${versionedServer.address().port}`;
const versionIndex = (dir) => JSON.parse(fs.readFileSync(path.join(versioned_site, "papers", "2601.00001", dir, "data", "index.json")));

// A paper whose one audit pins the latest manuscript and read another PDF than arXiv's (#55),
// built by the site's own code: it is shown at the audited manuscript, not joined by printed
// number to the statements of arXiv's PDF. Served at the root of its own origin.
const one_site = fs.mkdtempSync(path.join(os.tmpdir(), "mc-site-one-version-"));
const oneBuild = spawnSync(process.env.PYTHON || "python3", ["-c", `
import sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[2]); sys.path.insert(0, sys.argv[3])
import build, claims, prepare
import test_paper_versions as t
from test_snapshot import registry
out, reader = Path(sys.argv[1]), Path(sys.argv[4])
work = Path(tempfile.mkdtemp())
root = t.write_version_fixture(work / "latest", t.MANUSCRIPT)
older = (t.AUDIT.parent.parent / "toy-audit-0.1.5" / "data" / "papers" / "T.pdf").read_bytes()
def fetch(url, limit=100_000_000, headers=None):
    if url.startswith(t.LATEST_URL) and (root / url[len(t.LATEST_URL):]).is_file():
        return (root / url[len(t.LATEST_URL):]).read_bytes()
    if url.startswith("https://export.arxiv.org/pdf/2601.00001"):
        return older
    raise OSError("offline")
claims.fetch, claims.alignment = fetch, lambda r, c: None
prepare.prepare(registry(work, t.entry(t.TWO[:1])), work / "snapshot", work / "cache", log=lambda m: None)
build.build(out, reader, work / "snapshot")
`, one_site, path.join(here, "..", "scripts"), here, path.join(site, "read")], { encoding: "utf8" });
if (oneBuild.status !== 0) throw new Error(oneBuild.stderr);
const oneServer = http.createServer((req, res) => {
  let p = path.join(one_site, decodeURIComponent(req.url.split("?")[0]));
  if (fs.existsSync(p) && fs.statSync(p).isDirectory()) p = path.join(p, "index.html");
  if (!p.startsWith(one_site) || !fs.existsSync(p)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "content-type": types[path.extname(p)] || "application/octet-stream" });
  fs.createReadStream(p).pipe(res);
}).listen(0);
const oneOrigin = `http://127.0.0.1:${oneServer.address().port}`;
const oneIndex = JSON.parse(fs.readFileSync(path.join(one_site, "papers", "2601.00001", "data", "index.json")));

// A paper whose one repository has three audits, each with its semantic summary (#32), built by
// the site's own code from a snapshot of the exported audits in tests/fixtures/semantic-audit/
// (see tests/test_audit_summaries.py): A and B as exported, and C, A's export with a summary
// that names another release than its audit. Served at the root of its own origin, with its
// reader at /read/; the audits themselves are served at their addresses by the browser check.
const semanticFixtures = path.join(fixtures, "semantic-audit");
const C_URL = "https://audit.example/even-sums/c/";
const summarised_site = fs.mkdtempSync(path.join(os.tmpdir(), "mc-site-summaries-"));
const summarisedBuild = spawnSync(process.env.PYTHON || "python3", ["-c", `
import shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[2]); sys.path.insert(0, sys.argv[3])
import build, claims, prepare
import test_audit_summaries as t
from test_snapshot import registry
out, reader, c_url = Path(sys.argv[1]), Path(sys.argv[4]), sys.argv[5]
work = Path(tempfile.mkdtemp())
shutil.copytree(t.FIXTURES / "a", work / "c")
t.edit_index(work / "c", lambda idx: idx["semantic"]["audit"].update(release="v-another"))
roots = {t.A_URL: t.FIXTURES / "a", t.B_URL: t.FIXTURES / "b", c_url: work / "c"}
def fetch(url, limit=100_000_000, headers=None):
    for base, root in roots.items():
        if url.startswith(base) and (root / url[len(base):]).is_file():
            return (root / url[len(base):]).read_bytes()
    raise OSError("offline")
claims.fetch, claims.alignment = fetch, lambda r, c: None
prepare.prepare(registry(work, t.paper(t.A, t.B, (c_url, "A. Auditor"))), work / "snapshot", None,
                log=lambda m: None)
build.build(out, reader, work / "snapshot")
`, summarised_site, path.join(here, "..", "scripts"), here, path.join(site, "read"), C_URL], { encoding: "utf8" });
if (summarisedBuild.status !== 0) throw new Error(summarisedBuild.stderr);
const summarisedServer = http.createServer((req, res) => {
  let p = path.join(summarised_site, decodeURIComponent(req.url.split("?")[0]));
  if (fs.existsSync(p) && fs.statSync(p).isDirectory()) p = path.join(p, "index.html");
  if (!p.startsWith(summarised_site) || !fs.existsSync(p)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "content-type": types[path.extname(p)] || "application/octet-stream" });
  fs.createReadStream(p).pipe(res);
}).listen(0);
const summarisedOrigin = `http://127.0.0.1:${summarisedServer.address().port}`;

// Three papers, each with one audit from tests/fixtures/map-audit/ (see tests/test_audit_maps.py):
// with a map, without one, and with a map that names another commit than its audit. Built by the
// site's own code and served at the root of their own origin, with the reader at /read/; the
// audits are served at their addresses (https://audit.example/toy-map/…) by the browser check.
const mapFixtures = path.join(fixtures, "map-audit");
const MAP_HOST = "https://audit.example/toy-map/";
const mapped_site = fs.mkdtempSync(path.join(os.tmpdir(), "mc-site-maps-"));
const mappedBuild = spawnSync(process.env.PYTHON || "python3", ["-c", `
import sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[2]); sys.path.insert(0, sys.argv[3])
import test_audit_maps as t
t.browser_site(Path(sys.argv[1]), Path(sys.argv[4]), Path(tempfile.mkdtemp()))
`, mapped_site, path.join(here, "..", "scripts"), here, path.join(site, "read")], { encoding: "utf8" });
if (mappedBuild.status !== 0) throw new Error(mappedBuild.stderr);
const mappedServer = http.createServer((req, res) => {
  let p = path.join(mapped_site, decodeURIComponent(req.url.split("?")[0]));
  if (fs.existsSync(p) && fs.statSync(p).isDirectory()) p = path.join(p, "index.html");
  if (!p.startsWith(mapped_site) || !fs.existsSync(p)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "content-type": types[path.extname(p)] || "application/octet-stream" });
  fs.createReadStream(p).pipe(res);
}).listen(0);
const mappedOrigin = `http://127.0.0.1:${mappedServer.address().port}`;
const mapDescriptor = (name) => JSON.parse(fs.readFileSync(path.join(mapFixtures, name, "audit.json")));

// Serves the map fixtures at their addresses, recording each request to the audits' host; `fail`
// makes the map documents unreadable.
async function serveMapAudits(pg, { fail = false } = {}) {
  const seen = [];
  await pg.route("https://paper.example/**", (r) => r.fulfill({ path: path.join(mapFixtures, "mapped", "data", "papers", "T.pdf"), contentType: "application/pdf" }));
  await pg.route(`${MAP_HOST}**`, (r) => {
    const rel = new URL(r.request().url()).pathname.slice("/toy-map/".length);
    seen.push(rel);
    const p = path.join(mapFixtures, rel);
    if (fail && /atlas/.test(rel)) return r.fulfill({ status: 404 });
    if (!p.startsWith(mapFixtures + path.sep) || !fs.existsSync(p)) return r.fulfill({ status: 404 });
    return r.fulfill({ path: p, contentType: types[path.extname(p)] || "application/octet-stream",
      headers: { "access-control-allow-origin": "*" } });
  });
  return seen;
}
const readerOf = (name) => `${mappedOrigin}/read/?audit=${encodeURIComponent(`${MAP_HOST}${name}/`)}`;
const mapCode = (urls) => urls.filter((u) => /\/MapView-[\w-]+\.(js|css)$/.test(u));

// A paper whose audit's map names a library it builds on (#74), and that library's own paper and
// audit, from tests/fixtures/library-audit/ (see tests/test_library_maps.py). Built by the site's
// own code and served at the root of their own origin; the audits are served at their addresses
// by the browser check, the base library's from `base/` (another revision than the toy paper was
// built against) unless a check chooses `base-built/` or none.
const libFixtures = path.join(fixtures, "library-audit");
const LADDER_HOST = "https://audit.example/toy-ladder/", BASE_HOST = "https://audit.example/toy-base/";
const library_site = fs.mkdtempSync(path.join(os.tmpdir(), "mc-site-libraries-"));
const libraryBuild = spawnSync(process.env.PYTHON || "python3", ["-c", `
import sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[2]); sys.path.insert(0, sys.argv[3])
import test_library_maps as t
t.browser_site(Path(sys.argv[1]), Path(sys.argv[4]), Path(tempfile.mkdtemp()))
`, library_site, path.join(here, "..", "scripts"), here, path.join(site, "read")], { encoding: "utf8" });
if (libraryBuild.status !== 0) throw new Error(libraryBuild.stderr);
const libraryServer = http.createServer((req, res) => {
  let p = path.join(library_site, decodeURIComponent(req.url.split("?")[0]));
  if (fs.existsSync(p) && fs.statSync(p).isDirectory()) p = path.join(p, "index.html");
  if (!p.startsWith(library_site) || !fs.existsSync(p)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "content-type": types[path.extname(p)] || "application/octet-stream" });
  fs.createReadStream(p).pipe(res);
}).listen(0);
const libraryOrigin = `http://127.0.0.1:${libraryServer.address().port}`;
const libJson = (...rel) => JSON.parse(fs.readFileSync(path.join(libFixtures, ...rel)));

// Serves the two audits at their addresses, recording each request; `base` is the fixture served
// at the base library's address (null: every request to it fails).
async function serveLibraryAudits(pg, { base = "base" } = {}) {
  const seen = [];
  await pg.route("https://paper.example/**", (r) => r.fulfill({ path: path.join(libFixtures, "ladder", "data", "papers", "T.pdf"), contentType: "application/pdf" }));
  await pg.route("https://audit.example/**", (r) => {
    const url = r.request().url();
    seen.push(url);
    const [root, rel] = url.startsWith(LADDER_HOST) ? ["ladder", url.slice(LADDER_HOST.length)]
      : url.startsWith(BASE_HOST) && base ? [base, url.slice(BASE_HOST.length)] : [null, null];
    const p = root && path.join(libFixtures, root, rel);
    if (!p || !p.startsWith(path.join(libFixtures, root) + path.sep) || !fs.existsSync(p)) return r.fulfill({ status: 404 });
    return r.fulfill({ path: p, contentType: types[path.extname(p)] || "application/octet-stream",
      headers: { "access-control-allow-origin": "*" } });
  });
  return seen;
}

// The paper pages, from the data written beside each.
const pages = fs.readdirSync(path.join(site, "papers"), { withFileTypes: true })
  .filter((d) => d.isDirectory() && fs.existsSync(path.join(site, "papers", d.name, "data", "index.json")))
  .map((d) => ({ slug: d.name, index: JSON.parse(fs.readFileSync(path.join(site, "papers", d.name, "data", "index.json"))) }));
const audited = (p) => (p.index.paper.formalisations || []).some((f) => (f.audits || []).length);

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
let failures = 0;

async function check(name, fn) {
  const pg = await browser.newPage({ viewport: { width: 1300, height: 900 } });
  pg.setDefaultTimeout(10000);
  const errors = [];
  pg.on("pageerror", (e) => errors.push(String(e)));
  try {
    await fn(pg);
    assert.deepEqual(errors, [], "no page errors");
    console.log(`ok   ${name}`);
  } catch (e) {
    failures++;
    console.log(`FAIL ${name}: ${e.message}`);
    if (process.env.SHOTS) { fs.mkdirSync(process.env.SHOTS, { recursive: true }); await pg.screenshot({ path: path.join(process.env.SHOTS, `failure-${failures}.png`), fullPage: true }); }
  } finally {
    await pg.close();
  }
}

await check("a paper with two formalisations (synthetic)", async (pg) => {
  await pg.goto(`${origin}/synthetic/`);
  const select = pg.locator("select[aria-label='Formalisation shown']");
  await select.waitFor();
  assert.deepEqual(await select.locator("option").allTextContents(), ["synthetic/alpha", "synthetic/beta"]);
  await pg.selectOption("select[aria-label='Formalisation shown']", "synthetic/beta");
  assert.equal(new URL(pg.url()).searchParams.get("project"), "synthetic/beta");
});

await check("a paper page shows its published audit's statuses at the canonical address", async (pg) => {
  await pg.goto(`${origin}/audited/papers/toy-paper/`);
  await pg.waitForSelector("nav.toc li");
  // Each listed claim carries its audit's status, for the audit's own project; scope decisions
  // are listed on request.
  const shown = await pg.locator(".reader-layout > nav.toc li a").evaluateAll((as) =>
    as.map((a) => [decodeURIComponent(a.getAttribute("href").split("/").pop()), a.title]));
  const expected = toyIndex.claims.filter((c) => !c.status_code.startsWith("scope."))
    .map((c) => [c.id, c.by_project["cgarryZA/MachineChecked"].status]);
  assert.deepEqual(shown, expected);
  assert.ok(shown.some(([, s]) => s === "formal: accepted") && shown.some(([, s]) => s === "formal: open"));
  assert.doesNotMatch(await pg.locator("body").textContent(), /no audit published/);
});

await check("a deep link to an audited claim opens the audit's record at its exact place", async (pg) => {
  const claim = toyIndex.claims.find((c) => c.status_code === "formal.accepted");
  await pg.goto(`${origin}/audited/papers/toy-paper/#/r/paper/read/P/${encodeURIComponent(claim.id)}`);
  const side = pg.locator(".reader-layout > .claim-view");
  await side.getByText(claim.number, { exact: false }).first().waitFor();
  // The audit's record of the claim, at the audited revision and its exact place.
  const text = await side.textContent();
  assert.match(text, /audited revision/i);
  assert.match(text, /exact location/);
  assert.doesNotMatch(text, /approximate/i);
  assert.equal(new URL(pg.url()).pathname, "/audited/papers/toy-paper/");
});

for (const width of [1300, 390]) await check(`a paper's versions, each on its own page, at ${width}px`, async (pg) => {
  await pg.setViewportSize({ width, height: 900 });
  // arXiv's PDF of v1, offline.
  await pg.route("https://arxiv.org/**", (r) => r.fulfill({ path: path.join(fixtures, "paper-audit", "toy", "data", "papers", "T.pdf"), contentType: "application/pdf" }));
  const statuses = async () => (await pg.locator(".reader-layout > nav.toc li a").evaluateAll((as) =>
    as.map((a) => a.title))).sort();
  const expected = (dir) => versionIndex(dir).claims.filter((c) => !c.status_code.startsWith("scope."))
    .map((c) => c.by_project["cgarryZA/MachineChecked"].status).sort();
  // The plain address shows arXiv v1, with the drop-down between the two versions.
  await pg.goto(`${versionedOrigin}/papers/2601.00001/`);
  const select = pg.locator("select[aria-label='Paper version shown']");
  await select.waitFor();
  assert.deepEqual(await select.locator("option").allTextContents(), ["arXiv v1", "Latest manuscript (commit 956fe0b)"]);
  assert.equal(await select.inputValue(), "arxiv:2601.00001v1");
  await pg.waitForSelector("nav.toc li", { state: "attached" });
  // The contents list is a panel of its own at phone width.
  if (width > 700) assert.deepEqual(await statuses(), expected(""));
  // Its PDF is arXiv's v1.
  if (width > 700) await pg.locator(".pdf .page canvas").first().waitFor();
  // The panel names each audit's version and commit: this version's audit is the action, and the
  // other version's audit links to its page (#42).
  await pg.locator(".reader-tools button", { hasText: "Formalisations" }).click();
  const card = pg.locator(".info .card");
  await card.waitFor();
  const commit = versionIndex("").audits["cgarryZA/MachineChecked"].commit.slice(0, 12);
  assert.deepEqual((await card.locator(".audit.here .btn").allTextContents()).map((t) => t.trim()), ["Open the audit of arXiv v1"]);
  assert.match(await card.locator(".audit.here").textContent(), new RegExp(`by A\\. Author · commit ${commit}`));
  assert.deepEqual((await card.locator(".elsewhere a").allTextContents()).map((t) => t.trim()), ["Latest manuscript (commit 956fe0b)"]);
  assert.equal(new URL(await card.locator(".elsewhere a").getAttribute("href")).pathname, "/papers/2601.00001/manuscript-956fe0b/");
  await pg.getByRole("button", { name: "Close formalisations" }).click();
  // Choosing the manuscript opens its page, with the chosen formalisation and without a claim.
  await Promise.all([pg.waitForURL(/manuscript-956fe0b/), select.selectOption("manuscript:956fe0b")]);
  const url = new URL(pg.url());
  assert.equal(url.pathname, "/papers/2601.00001/manuscript-956fe0b/");
  assert.equal(url.searchParams.get("project"), "cgarryZA/MachineChecked");
  await pg.locator("select[aria-label='Paper version shown']").waitFor();
  assert.equal(await pg.locator("select[aria-label='Paper version shown']").inputValue(), "manuscript:956fe0b");
  await pg.waitForSelector("nav.toc li", { state: "attached" });
  await pg.locator(".reader-tools button", { hasText: "Formalisations" }).click();
  await pg.locator(".info .card").waitFor();
  assert.deepEqual((await pg.locator(".info .audit.here .btn").allTextContents()).map((t) => t.trim()), ["Open the audit of Latest manuscript (commit 956fe0b)"]);
  assert.deepEqual((await pg.locator(".info .elsewhere a").allTextContents()).map((t) => t.trim()), ["arXiv v1"]);
  await pg.getByRole("button", { name: "Close formalisations" }).click();
  // Each version's page keeps its own audit's statuses.
  if (width > 700) assert.deepEqual(await statuses(), expected("manuscript-956fe0b"));
  // The manuscript is shown from the PDF its audit carries, the audit's claims at their exact
  // places in it.
  if (width > 700) {
    await pg.locator(".pdf .page .band").first().waitFor();
    assert.equal(await pg.locator(".pdf .page .band.approximate").count(), 0);
  }
  // A deep link to a claim opens it in its own version's page.
  const claim = versionIndex("manuscript-956fe0b").claims.find((c) => c.status_code === "formal.accepted");
  await pg.goto(`${versionedOrigin}/papers/2601.00001/manuscript-956fe0b/#/r/paper/read/P/${encodeURIComponent(claim.id)}`);
  await pg.locator(".reader-layout > .claim-view").getByText(claim.number, { exact: false }).first().waitFor();
  assert.equal(await pg.locator("select[aria-label='Paper version shown']").inputValue(), "manuscript:956fe0b");
  assert.ok(await pg.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  if (process.env.SHOTS) { fs.mkdirSync(process.env.SHOTS, { recursive: true }); await pg.screenshot({ path: path.join(process.env.SHOTS, `versions-${width}.png`) }); }
});

for (const width of [1300, 390]) await check(`a claim links to what it became in the other version, at ${width}px`, async (pg) => {
  await pg.setViewportSize({ width, height: 900 });
  await pg.route("https://arxiv.org/**", (r) => r.fulfill({ path: path.join(fixtures, "paper-audit", "toy", "data", "papers", "T.pdf"), contentType: "application/pdf" }));
  const v1 = versionIndex("v1"), latest = versionIndex("manuscript-956fe0b");
  const side = pg.locator(".reader-layout > .claim-view");
  const open = async (dir, claim) => {
    await pg.goto(`${versionedOrigin}/papers/2601.00001/${dir}#/r/paper/read/P/${encodeURIComponent(claim.id)}`);
    await side.getByText(claim.number, { exact: false }).first().waitFor();
  };
  const lines = async () => (await side.locator(".counterpart").allTextContents()).map((t) => t.trim());
  // On arXiv v1, a claim whose statement the manuscript changed links to it there.
  const theorem = v1.claims.find((c) => c.number === "Theorem 2.5");
  await open("v1/", theorem);
  await side.locator(".counterpart").first().waitFor();
  assert.deepEqual(await lines(), ["Theorem 2.5 in Latest manuscript (commit 956fe0b), statement changed."]);
  const there = theorem.counterparts[0].claims[0].id;
  assert.ok(latest.claims.some((c) => c.id === there));
  await Promise.all([pg.waitForURL(/manuscript-956fe0b/), side.locator(".counterpart a").click()]);
  const url = new URL(pg.url());
  assert.equal(url.pathname, "/papers/2601.00001/manuscript-956fe0b/");
  assert.equal(decodeURIComponent(url.hash.split("/").pop()), there);
  assert.equal(url.searchParams.get("project"), "cgarryZA/MachineChecked");
  // The manuscript's page opens on that claim, which links back.
  await pg.locator("select[aria-label='Paper version shown']").waitFor();
  assert.equal(await pg.locator("select[aria-label='Paper version shown']").inputValue(), "manuscript:956fe0b");
  await side.getByText("Theorem 2.5", { exact: false }).first().waitFor();
  await side.locator(".counterpart").first().waitFor();
  assert.deepEqual(await lines(), ["Theorem 2.5 in arXiv v1, statement changed."]);
  assert.equal(new URL(await side.locator(".counterpart a").getAttribute("href")).pathname, "/papers/2601.00001/v1/");
  // An unchanged claim says so; a claim the manuscript no longer has, and one it adds, say so
  // without a link.
  await open("v1/", v1.claims.find((c) => c.number === "Definition 1.1"));
  await side.locator(".counterpart").first().waitFor();
  assert.deepEqual(await lines(), ["Definition 1.1 in Latest manuscript (commit 956fe0b), same statement."]);
  await open("v1/", v1.claims.find((c) => c.number === "Remark 3.1"));
  await side.locator(".counterpart").first().waitFor();
  assert.deepEqual(await lines(), ["Removed in Latest manuscript (commit 956fe0b)."]);
  assert.equal(await side.locator(".counterpart a").count(), 0);
  await open("manuscript-956fe0b/", latest.claims.find((c) => c.number === "Remark 3.2"));
  await side.locator(".counterpart").first().waitFor();
  assert.deepEqual(await lines(), ["New in this version: not in arXiv v1."]);
  assert.ok(await pg.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  if (process.env.SHOTS) { fs.mkdirSync(process.env.SHOTS, { recursive: true }); await pg.screenshot({ path: path.join(process.env.SHOTS, `counterparts-${width}.png`) }); }
});

for (const width of [1300, 390]) await check(`a paper whose one audit read another PDF opens at the audited version, at ${width}px`, async (pg) => {
  await pg.setViewportSize({ width, height: 900 });
  assert.equal(oneIndex.version, "manuscript:956fe0b");
  await pg.goto(`${oneOrigin}/papers/2601.00001/`);
  await pg.waitForSelector("nav.toc li", { state: "attached" });
  // The audit's own claims, with its statuses, on the PDF the audit read (served beside the page).
  if (width > 700) {
    const shown = await pg.locator(".reader-layout > nav.toc li a").evaluateAll((as) => as.map((a) => a.title));
    assert.deepEqual(shown.sort(), oneIndex.claims.filter((c) => !c.status_code.startsWith("scope."))
      .map((c) => c.by_project["cgarryZA/MachineChecked"].status).sort());
    await pg.locator(".pdf .page canvas").first().waitFor();
  }
  // One version: no drop-down; the panel names the version the audit pins.
  assert.equal(await pg.locator("select[aria-label='Paper version shown']").count(), 0);
  await pg.locator(".reader-tools button", { hasText: "Formalisations" }).click();
  await pg.locator(".info .card").waitFor();
  assert.deepEqual((await pg.locator(".info .audit.here .btn").allTextContents()).map((t) => t.trim()),
    ["Open the audit of Latest manuscript (commit 956fe0b)"]);
  // A claim opens at the audit's exact place.
  const claim = oneIndex.claims.find((c) => c.status_code === "formal.accepted");
  await pg.goto(`${oneOrigin}/papers/2601.00001/#/r/paper/read/P/${encodeURIComponent(claim.id)}`);
  const side = pg.locator(".reader-layout > .claim-view");
  await side.getByText(claim.number, { exact: false }).first().waitFor();
  const text = await side.textContent();
  assert.match(text, /exact location/);
  assert.doesNotMatch(text, /approximate/i);
  assert.ok(await pg.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
});

// Each listed audit's semantic summary (#32), in the pinned reader's Formalisations dialog: the
// counts its export gives, unit by unit, as the static page shows them, each linked to that
// audit's Overview filtered to the claims it counts; a summary the site could not show says why,
// under its audit's link.
await check("each listed audit shows the semantic summary it exports, linked to its Overview", async (pg) => {
  await pg.route("https://paper.example/**", (r) => r.fulfill({ path: path.join(semanticFixtures, "a", "data", "papers", "P.pdf"), contentType: "application/pdf" }));
  await pg.route("https://audit.example/even-sums/**", (r) => {
    const p = path.join(semanticFixtures, new URL(r.request().url()).pathname.slice("/even-sums/".length));
    if (!p.startsWith(semanticFixtures + path.sep) || !fs.existsSync(p)) return r.fulfill({ status: 404 });
    return r.fulfill({ path: p, contentType: types[path.extname(p)] || "application/octet-stream",
      headers: { "access-control-allow-origin": "*" } });
  });
  const exported = (name) => JSON.parse(fs.readFileSync(path.join(semanticFixtures, name, "data", "index.json"))).semantic;
  const PARAM = { coverage: "coverage", basis: "basis", review: "review", findings: "finding" };
  // Where a link leads: the page, the audit it opens, and the reader's route and filters.
  const target = (href) => {
    const u = new URL(href, summarisedOrigin), [route, query] = u.hash.slice(1).split("?");
    return { page: u.pathname, audit: u.searchParams.get("audit"), route, filters: Object.fromEntries(new URLSearchParams(query || "")) };
  };
  await pg.goto(`${summarisedOrigin}/papers/even-sums/`);
  await pg.waitForSelector("nav.toc li", { state: "attached" });
  await pg.locator(".reader-tools button", { hasText: "Formalisations" }).click();
  const panel = pg.locator(".info-dialog[open] .info");
  await panel.locator(".semantic").first().waitFor();
  assert.equal(await panel.locator(".semantic").count(), 2);
  const audits = [["a", "https://audit.example/even-sums/a/", "A. Auditor"], ["b", "https://audit.example/even-sums/b/", "B. Auditor"]];
  const links = [];
  for (const [name, url, author] of audits) {
    const s = exported(name), block = s.papers.P, release = s.audit.release;
    const sum = panel.locator(`.semantic[data-audit="${url}"]`);
    assert.equal(await sum.getAttribute("data-digest"), s.digest);
    // Under its own audit's line, which names its author.
    const [opens, says] = await sum.evaluate((el) => [el.previousElementSibling.querySelector("a").getAttribute("href"), el.previousElementSibling.textContent]);
    assert.equal(opens, "/read/?audit=" + encodeURIComponent(url));
    assert.ok(says.includes(`by ${author}`), says);
    // Every positive count of the export, and nothing else: the selected readings' correspondence
    // and evidence basis, and the reviews and findings, for each unit with claims.
    const want = [];
    for (const unit of ["statements", "notation", "proof_steps"]) {
      if (!(block.inventory[unit].records > 0)) continue;
      for (const [dim, table] of [["coverage", block.coverage[s.selected][unit]], ["basis", block.basis[s.selected][unit]],
                                  ["review", block.review[unit]], ["findings", block.findings[unit]]]) {
        for (const [key, n] of Object.entries(table)) if (n > 0) want.push([unit, dim, key, n]);
      }
    }
    const shown = await sum.locator(".unit [data-dimension] a").evaluateAll((as) => as.map((a) => ({
      unit: a.closest(".unit").dataset.unit, dim: a.closest("[data-dimension]").dataset.dimension,
      key: a.dataset.key, text: a.textContent, href: a.getAttribute("href") })));
    const key = ([unit, dim, k, n]) => `${unit} ${dim} ${k} ${n}`;
    assert.deepEqual(shown.map((x) => key([x.unit, x.dim, x.key, Number(x.text.match(/\((\d+)\)$/)?.[1])])).sort(), want.map(key).sort());
    for (const x of shown) {
      assert.deepEqual(target(x.href), { page: "/read/", audit: url, route: `/r/${release}/overview`,
        filters: { set: s.selected, unit: x.unit, [PARAM[x.dim]]: x.key } });
      links.push({ url, digest: s.digest, href: x.href, dim: x.dim, key: x.key, n: Number(x.text.match(/\((\d+)\)$/)[1]) });
    }
    // The static page shows the same summary: its words, counts and links.
    const plainPage = pg.locator(`.wrap .semantic[data-digest="${s.digest}"]`);
    assert.equal(await plainPage.locator("p").first().textContent(), (await sum.locator("p").first().textContent()).trim());
    assert.deepEqual((await plainPage.locator("ul strong").allTextContents()).map((t) => t.replace(/\.$/, "")),
      (await sum.locator(".unit .head").allTextContents()).map((t) => t.trim()));
    const pairs = (as) => as.map((a) => [a.textContent, a.getAttribute("href")]);
    assert.deepEqual((await plainPage.locator("ul a").evaluateAll(pairs)).map(([t, h]) => [t, target(h)]),
      shown.map((x) => [x.text, target(x.href)]));
    // Other sets of readings are linked, counted apart.
    const others = s.sets.filter((o) => o.id !== s.selected);
    const apart = await sum.locator(".others a").evaluateAll(pairs);
    assert.deepEqual(apart.map(([, h]) => target(h)), others.map((o) => ({ page: "/read/", audit: url, route: `/r/${release}/overview`, filters: { set: o.id, unit: "statements" } })));
    assert.deepEqual((await plainPage.locator("p a").evaluateAll(pairs)).map(([t, h]) => [t, target(h)]),
      apart.map(([t, h]) => [t, target(h)]));
    for (const [, h] of apart) links.push({ url, digest: s.digest, href: h, set: target(h).filters.set });
  }
  assert.ok(links.some((l) => l.set), "a set of readings counted apart");
  // The reviewed composition is a basis of statements counted under one correspondence, never a
  // correspondence of its own; unresolved and not assessed are counted apart.
  const a = panel.locator('.semantic[data-audit="https://audit.example/even-sums/a/"] .unit[data-unit="statements"]');
  assert.equal(await a.locator('[data-dimension="basis"] a[data-key="reviewed_composition"]').count(), 1);
  assert.equal(await a.locator('[data-dimension="coverage"] a[data-key="reviewed_composition"]').count(), 0);
  assert.equal(await a.locator('[data-dimension="coverage"] a[data-key="unresolved"]').count(), 1);
  assert.equal(await a.locator('[data-dimension="coverage"] a[data-key="not_assessed"]').count(), 1);
  // C's summary names another release than its audit: it says so under C's own link, with no count.
  const c = panel.locator(`.semantic-state[data-audit="${C_URL}"]`);
  assert.equal(await c.getAttribute("data-state"), "incompatible");
  assert.equal((await c.textContent()).trim(), "Semantic summary incompatible: The summary names another release than its audit.");
  assert.equal(await c.evaluate((el) => el.previousElementSibling.querySelector("a").getAttribute("href")), "/read/?audit=" + encodeURIComponent(C_URL));
  assert.match(await pg.locator(".wrap").innerHTML(), /Semantic summary incompatible: The summary names another release than its audit\./);
  await pg.getByRole("button", { name: "Close formalisations" }).click();
  // Each count's link, opened as from the paper's page, opens its audit's own Overview, with the
  // same summary, on the claims it counts.
  for (const l of links) {
    await pg.goto("about:blank");
    await pg.goto(new URL(l.href, summarisedOrigin).href);
    const overview = pg.locator(`.coverage .semantic[data-digest="${l.digest}"]`);
    await overview.waitFor();
    if (l.set) {
      assert.equal(await pg.locator(".coverage .readings select").inputValue(), l.set);
      continue;
    }
    await pg.locator(".coverage .count").filter({ hasText: new RegExp(`^${l.n} claims?\\b`) }).waitFor();
    const listed = pg.locator(".coverage .claims li");
    assert.equal(await listed.count(), l.n, `${l.href}`);
    if (l.dim !== "findings") {
      assert.deepEqual(await listed.evaluateAll((lis, d) => lis.map((li) => li.dataset[d]), l.dim), Array(l.n).fill(l.key), `${l.href}`);
    }
  }
});

// The map of an audit's formalisation (#69), in the reader TOOL_VERSION pins.
await check("an audit with a map opens it at /read/, its code and data fetched only then", async (pg) => {
  const seen = await serveMapAudits(pg);
  const requested = [];
  pg.on("request", (r) => requested.push(r.url()));
  const d = mapDescriptor("mapped");
  await pg.goto(readerOf("mapped"));
  await pg.waitForSelector("nav.toc li", { state: "attached" });
  await pg.waitForLoadState("networkidle");
  assert.deepEqual(mapCode(requested), []);
  assert.ok(!seen.some((u) => /atlas/.test(u)), seen.join(" "));
  const button = pg.locator("header a.aux", { hasText: /^Map$/ });
  assert.equal(await button.count(), 1);
  await button.click();
  await pg.locator(".map-canvas, .table-pane").first().waitFor();
  assert.equal(new URL(pg.url()).hash, `#/r/${d.release}/map`);
  // The drawing code comes from the site's reader, the map from the audit's own host.
  assert.ok(mapCode(requested).length >= 1 && mapCode(requested).every((u) => u.startsWith(`${mappedOrigin}/read/assets/`)), requested.join(" "));
  assert.ok(seen.includes("mapped/data/atlas.json"));
  assert.ok(!requested.some((u) => /atlas/.test(u) && !u.startsWith(MAP_HOST)));
  assert.match(await pg.locator("body").innerText(), /30 declarations · 42 dependencies/);
});

await check("every string of an audit's map is shown as text", async (pg) => {
  await serveMapAudits(pg);
  const d = mapDescriptor("mapped");
  const atlas = JSON.parse(fs.readFileSync(path.join(mapFixtures, "mapped", "data", "atlas.json")));
  const label = atlas.clusters.list.map((c) => c.label).find((l) => l.includes("<img"));
  assert.ok(label, "the fixture has a cluster label holding HTML");
  // The clusters' list, and a declaration whose docstring holds a script.
  await pg.goto(`${readerOf("mapped")}#/r/${d.release}/map?decl=Toy.Ladder.rung`);
  const card = pg.locator(".map-card");
  await card.waitFor();
  await card.getByText("<script>", { exact: false }).first().waitFor();
  assert.match(await card.innerText(), /<script>document\.title = "doc ran"<\/script>/);
  await pg.getByRole("button", { name: "Clusters", exact: true }).click();
  await pg.locator("#pop-clusters").getByText(label, { exact: false }).first().waitFor();
  // The label as table text too.
  await pg.keyboard.press("Escape");
  await pg.getByRole("button", { name: "Show as a table" }).click();
  await pg.locator(".table-pane").getByText(label, { exact: false }).first().waitFor({ state: "attached" });
  assert.equal(await pg.title(), "MachineChecked");
  assert.equal(await pg.locator('img[src="x"], .map-card script, .table-pane script').count(), 0);
});

await check("an audit without a map shows no Map button and fetches no map", async (pg) => {
  const seen = await serveMapAudits(pg);
  const requested = [];
  pg.on("request", (r) => requested.push(r.url()));
  await pg.goto(readerOf("no-map"));
  await pg.waitForSelector("nav.toc li", { state: "attached" });
  assert.equal(await pg.locator("header a.aux", { hasText: /^Map$/ }).count(), 0);
  // Its address says why there is none, as the audit's data does.
  const index = JSON.parse(fs.readFileSync(path.join(mapFixtures, "no-map", "data", "index.json")));
  await pg.goto(`${readerOf("no-map")}#/r/${index.release}/map`);
  await pg.getByText(index.atlas_unavailable).waitFor();
  assert.deepEqual(mapCode(requested), []);
  assert.ok(!seen.some((u) => /atlas/.test(u)));
});

await check("a map that names another commit than its audit is not drawn, and the reader says why", async (pg) => {
  const seen = await serveMapAudits(pg);
  const d = mapDescriptor("other-commit");
  await pg.goto(`${readerOf("other-commit")}#/r/${d.release}/map`);
  const why = pg.locator('[role="alert"], [role="status"]').filter({ hasText: /another (project )?commit/i });
  await why.first().waitFor();
  assert.ok(seen.includes("other-commit/data/atlas.json"));
  assert.equal(await pg.locator(".map-canvas, .table-pane").count(), 0);
  // The rest of the audit keeps working.
  await pg.locator("header a.aux", { hasText: /^Overview$/ }).click();
  await pg.locator(".coverage").first().waitFor();
});

await check("a map the browser cannot load leaves the rest of the audit working", async (pg) => {
  await serveMapAudits(pg, { fail: true });
  const d = mapDescriptor("mapped");
  await pg.goto(`${readerOf("mapped")}#/r/${d.release}/map`);
  await pg.locator('[role="alert"]').first().waitFor();
  assert.equal(await pg.locator(".map-canvas").count(), 0);
  await pg.locator("header a.aux", { hasText: /^Overview$/ }).click();
  await pg.locator(".coverage").first().waitFor();
  await pg.locator("header a.aux", { hasText: /^Map$/ }).waitFor();
});

await check("a paper's page names its audit's map and opens it", async (pg) => {
  await serveMapAudits(pg);
  const d = mapDescriptor("mapped");
  await pg.goto(`${mappedOrigin}/papers/toy-map/`);
  const line = pg.locator(".wrap .map");
  await line.waitFor({ state: "attached" });
  const link = line.locator("a", { hasText: "Map: 30 declarations, 42 dependencies" });
  assert.equal(await link.getAttribute("href"), `/read/?audit=${encodeURIComponent(`${MAP_HOST}mapped/`)}#/r/${d.release}/map`);
  assert.equal(await line.locator("a[data-map-data]").getAttribute("href"), `${MAP_HOST}mapped/data/atlas.json`);
  await pg.goto(new URL(await link.getAttribute("href"), mappedOrigin).href);
  await pg.locator(".map-canvas, .table-pane").first().waitFor();
  // The other papers: no line without a map, and why for the map that names another commit.
  await pg.goto(`${mappedOrigin}/papers/toy-map-plain/`);
  await pg.locator(".wrap").first().waitFor({ state: "attached" });
  assert.equal(await pg.locator(".wrap .map").count(), 0);
  assert.doesNotMatch(await pg.locator(".wrap").first().innerHTML(), /Map[: ]/);
  await pg.goto(`${mappedOrigin}/papers/toy-map-other/`);
  assert.match(await pg.locator(".wrap").first().innerHTML(), /Map incompatible: The map names another project commit than its audit\./);
});

// What a visitor pays for the map (#72). A first load fetches none of the map's code or data;
// opening the Map view fetches its code from the reader and its document from the audit's host.
// FIRST_LOAD_BUDGET bounds the reader's own files (JavaScript, CSS, fonts, under /read/; bytes
// as served, before compression) that opening an audit at /read/ fetches; a release whose
// reader exceeds it fails here. To change it, change the number below and the README's
// "First-load budget", saying why in the pull request.
const FIRST_LOAD_BUDGET = { bytes: 3_000_000, requests: 8 };

// Every response a page receives, with its body's size in bytes.
function traffic(pg) {
  const got = [];
  pg.on("response", async (r) => {
    let bytes = 0;
    try { bytes = (await r.body()).length; } catch { /* a redirect or an aborted request */ }
    got.push({ url: r.url(), bytes });
  });
  return got;
}
const sum = (rs) => rs.reduce((n, r) => n + r.bytes, 0);
const isMap = (u) => /atlas|\/MapView-[\w-]+\.(js|css)$/.test(u);

await check("a paper's page and the reader's first load fetch nothing of the map until it opens", async (pg) => {
  const d = mapDescriptor("mapped");
  // The same page twice: as served, and with every map file refused. A first load that fetches
  // nothing of the map transfers the same requests and bytes either way.
  const load = async (refuse) => {
    const p = await browser.newPage({ viewport: { width: 1300, height: 900 } });
    await serveMapAudits(p, { fail: refuse });
    if (refuse) await p.route(/\/MapView-[\w-]+\.(js|css)$/, (r) => r.fulfill({ status: 404 }));
    const got = traffic(p);
    await p.goto(`${mappedOrigin}/papers/toy-map/`);
    await p.waitForSelector("nav.toc li", { state: "attached" });
    await p.waitForLoadState("networkidle");
    await p.close();
    return got;
  };
  const served = await load(false), refused = await load(true);
  assert.deepEqual(served.filter((r) => isMap(r.url)), []);
  assert.deepEqual(served.map((r) => r.url).sort(), refused.map((r) => r.url).sort());
  assert.equal(sum(served), sum(refused));
  // The reader on the audit: counted before and after the Map view opens.
  await serveMapAudits(pg);
  const got = traffic(pg);
  await pg.goto(readerOf("mapped"));
  await pg.waitForSelector("nav.toc li", { state: "attached" });
  await pg.waitForLoadState("networkidle");
  const before = got.slice();
  assert.deepEqual(before.filter((r) => isMap(r.url)), []);
  await pg.locator("header a.aux", { hasText: /^Map$/ }).click();
  await pg.locator(".map-canvas, .table-pane").first().waitFor();
  await pg.waitForLoadState("networkidle");
  const added = got.slice(before.length);
  const atlas = fs.statSync(path.join(mapFixtures, "mapped", "data", "atlas.json")).size;
  assert.ok(added.some((r) => r.url === `${MAP_HOST}mapped/data/atlas.json` && r.bytes === atlas), JSON.stringify(added));
  assert.ok(added.some((r) => /\/read\/assets\/MapView-[\w-]+\.js$/.test(r.url)));
  assert.ok(added.every((r) => isMap(r.url) || !r.url.startsWith(MAP_HOST)), JSON.stringify(added));
  console.log(`     first load: ${before.length} requests, ${sum(before)} bytes; the Map view adds ${added.length} requests, ${sum(added)} bytes`);
  assert.equal(new URL(pg.url()).hash, `#/r/${d.release}/map`);
});

await check("the reader's first load stays within its budget", async (pg) => {
  await serveMapAudits(pg);
  const got = traffic(pg);
  await pg.goto(readerOf("mapped"));
  await pg.waitForSelector("nav.toc li", { state: "attached" });
  await pg.waitForLoadState("networkidle");
  const own = got.filter((r) => r.url.startsWith(`${mappedOrigin}/read/`) && !/\.(pdf|json)$/.test(r.url));
  console.log(`     the reader's own files on first load: ${own.length} requests, ${sum(own)} bytes (budget ${FIRST_LOAD_BUDGET.requests}, ${FIRST_LOAD_BUDGET.bytes})`);
  assert.ok(sum(own) <= FIRST_LOAD_BUDGET.bytes, `${sum(own)} bytes: over the first-load budget of ${FIRST_LOAD_BUDGET.bytes}`);
  assert.ok(own.length <= FIRST_LOAD_BUDGET.requests, `${own.length} requests: over the first-load budget of ${FIRST_LOAD_BUDGET.requests}`);
});

await check("the map at phone width: a bar of controls, the card a bottom sheet, no sideways scroll", async (pg) => {
  await pg.setViewportSize({ width: 390, height: 844 });
  await serveMapAudits(pg);
  const d = mapDescriptor("mapped");
  const sideways = () => pg.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1);
  await pg.goto(`${readerOf("mapped")}#/r/${d.release}/map`);
  await pg.locator(".map-canvas").waitFor();
  // The controls are one bar of buttons, their panels folded until chosen.
  const bar = pg.getByRole("toolbar", { name: "Map tools" });
  const boxes = await bar.getByRole("button").evaluateAll((bs) => bs.map((b) => b.getBoundingClientRect()).map((r) => [r.top, r.left, r.right]));
  assert.ok(boxes.length >= 3);
  assert.ok(boxes.every(([top]) => Math.abs(top - boxes[0][0]) < 2), "the controls fold into one row");
  assert.ok(boxes.every(([, l, r]) => l >= 0 && r <= 390));
  assert.equal(await pg.locator(".pop:visible").count(), 0);
  assert.ok(await sideways());
  // A panel opens over the map, inside the screen.
  await pg.getByRole("button", { name: "Clusters", exact: true }).click();
  await pg.locator("#pop-clusters").waitFor();
  assert.ok(await sideways());
  // The declaration's card is a sheet along the bottom of the screen.
  await pg.goto(`${readerOf("mapped")}#/r/${d.release}/map?decl=Toy.Ladder.rung`);
  await pg.reload();
  const card = pg.locator(".map-card");
  await card.waitFor();
  const [box, height] = await card.evaluate((c) => {
    const sheet = c.closest(".right") || c, r = sheet.getBoundingClientRect();
    return [{ top: r.top, bottom: r.bottom, left: r.left, right: r.right }, innerHeight];
  });
  assert.ok(box.bottom >= height - 24 && box.bottom <= height + 1, JSON.stringify(box));
  assert.ok(box.top >= height * 0.3, `the sheet leaves the top of the map: ${JSON.stringify(box)}`);
  assert.ok(box.left >= 0 && box.right <= 390 && box.right - box.left >= 390 - 40, JSON.stringify(box));
  assert.ok(await sideways());
  if (process.env.SHOTS) { fs.mkdirSync(process.env.SHOTS, { recursive: true }); await pg.screenshot({ path: path.join(process.env.SHOTS, "map-390.png") }); }
});

await check("without WebGL the Map view is its table", async (pg) => {
  await pg.addInitScript(() => {
    const get = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (kind, ...rest) {
      return /webgl/i.test(String(kind)) ? null : get.call(this, kind, ...rest);
    };
  });
  await serveMapAudits(pg);
  const d = mapDescriptor("mapped");
  await pg.goto(`${readerOf("mapped")}#/r/${d.release}/map`);
  const pane = pg.locator(".table-pane");
  await pane.waitFor();
  assert.match(await pane.locator('[role="status"]').textContent(), /WebGL/);
  assert.equal(await pg.locator(".map-canvas").count(), 0);
  assert.equal(await pg.locator('main [role="alert"]').count(), 0);
  assert.equal(await pane.locator("tbody tr[data-decl]").count(), d.map.declarations);
  // A row opens its declaration's card.
  await pane.locator('tbody tr[data-decl="Toy.Ladder.rung"] th a').click();
  await pg.locator(".map-card").waitFor();
});

// A map with what it builds on (#74): opened from the paper's page by the reader's `with=`, the
// neighbour's map fetched from its own host only then, each map attributed, maps of different
// revisions said to be so, and the page standing when a document fails to load.
const builtOn = () => libJson("base-built", "audit.json").formalisation.commit;
const later = () => libJson("base", "audit.json");
async function openLibraries(pg) {
  await pg.locator(".map-canvas, .table-pane").first().waitFor();
  await pg.getByRole("button", { name: "Libraries", exact: true }).click();
  return pg.locator("#pop-libraries");
}

await check("a paper's page names what its map builds on and fetches none of it", async (pg) => {
  const seen = await serveLibraryAudits(pg);
  await pg.goto(`${libraryOrigin}/papers/toy-ladder/`);
  await pg.waitForSelector("nav.toc li", { state: "attached" });
  await pg.waitForLoadState("networkidle");
  assert.deepEqual(seen.filter((u) => /atlas|toy-base/.test(u)), []);
  const line = pg.locator(".wrap [data-builds-on] a");
  const release = libJson("ladder", "audit.json").release;
  assert.equal(await line.getAttribute("href"), `/read/?audit=${encodeURIComponent(LADDER_HOST)}#/r/${release}/map?with=ToyBase@${later().release}`);
  assert.equal(await line.textContent(), "With what it builds on: ToyBase");
  const nb = await pg.locator('.wrap li[data-neighbour="ToyBase"]').textContent();
  assert.match(nb, new RegExp(`built against commit ${builtOn().slice(0, 12)}`));
  assert.match(nb, new RegExp(`B\\. Author's audit of example/toy-base at commit ${later().formalisation.commit.slice(0, 12)}, release ${later().release}`));
  // The reader's Formalisations dialog shows the same map and link from the site's record.
  await pg.locator(".reader-tools button", { hasText: "Formalisations" }).click();
  const dialog = pg.locator(".info-dialog[open] .info");
  const withLink = dialog.locator("[data-map-with] a");
  await withLink.waitFor();
  assert.equal(await withLink.textContent(), "With what it builds on: ToyBase");
  const target = new URL(await withLink.getAttribute("href"), libraryOrigin);
  assert.equal(target.searchParams.get("audit"), LADDER_HOST);
  assert.equal(new URLSearchParams(target.hash.split("?")[1]).get("with"), `ToyBase@${later().release}`);
  assert.match(await dialog.locator('[data-neighbour="ToyBase"]').textContent(), new RegExp(`its map at release ${later().release}`));
  assert.match(await dialog.locator("[data-map-view]").textContent(), /^Map: \d+ declarations, \d+ dependencies$/);
  assert.deepEqual(seen.filter((u) => /atlas|toy-base/.test(u)), []);
  // The link opens the map with its library at that release.
  await pg.goto(target.href);
  const panel = await openLibraries(pg);
  await panel.getByText("Its own map, of example/toy-base", { exact: false }).waitFor();
  assert.equal(await pg.locator("[data-library-release]").count(), 0);
});

await check("a link made with a library's earlier release says the map has moved on", async (pg) => {
  await serveLibraryAudits(pg);
  const release = libJson("ladder", "audit.json").release, old = libJson("base-built", "audit.json").release;
  await pg.goto(`${libraryOrigin}/read/?audit=${encodeURIComponent(LADDER_HOST)}#/r/${release}/map?with=ToyBase@${old}`);
  const notice = pg.locator('[data-library-release="ToyBase"]');
  await notice.waitFor();
  assert.equal((await notice.textContent()).trim(), `The map of ToyBase is now of release ${later().release}, not ${old} as this link was made with.`);
  assert.equal(await notice.getAttribute("role"), "status");
});

await check("with what it builds on: the neighbour's map from its own host, of another revision, said so", async (pg) => {
  const seen = await serveLibraryAudits(pg);
  const got = traffic(pg);
  const release = libJson("ladder", "audit.json").release;
  await pg.goto(`${libraryOrigin}/read/?audit=${encodeURIComponent(LADDER_HOST)}#/r/${release}/map?with=ToyBase`);
  const panel = await openLibraries(pg);
  await panel.getByText("Its own map, of example/toy-base", { exact: false }).waitFor();
  const text = (await panel.innerText()).replace(/\s+/g, " ");
  const made = later().formalisation.commit.slice(0, 7), pinned = builtOn().slice(0, 7);
  assert.match(text, new RegExp(`Its own map, of example/toy-base at commit ${made}, release ${later().release}`));
  assert.match(text, /It carries none of this audit's claims or statuses/);
  // One name, used twice, is not on the neighbour's map: both counted, with both commits.
  assert.match(text, new RegExp(`made from another commit of it \\(${made}\\) than the one toy-paper was built against \\(${pinned}\\): 1 name that toy-paper uses 2 times was not found on it, and it has no thread: ToyBase\\.old_bound`));
  // The neighbour's map came from its own address, and nothing else of its host was read.
  assert.deepEqual(seen.filter((u) => u.startsWith(BASE_HOST)), [`${BASE_HOST}data/atlas.json`]);
  await pg.waitForLoadState("networkidle");
  const own = got.filter((r) => r.url.startsWith(`${libraryOrigin}/read/`) && !/\.(pdf|json)$/.test(r.url) && !/MapView/.test(r.url));
  const data = got.filter((r) => r.url.startsWith("https://audit.example/"));
  console.log(`     the combined view's first visit: ${got.length} requests, ${sum(got)} bytes; the reader's own files before the map ${own.length} requests, ${sum(own)} bytes (budget ${FIRST_LOAD_BUDGET.requests}, ${FIRST_LOAD_BUDGET.bytes}); the audits' data ${data.length} requests, ${sum(data)} bytes`);
  assert.ok(sum(own) <= FIRST_LOAD_BUDGET.bytes && own.length <= FIRST_LOAD_BUDGET.requests);
  // The address keeps the maps shown: opened again, it shows the neighbour again.
  assert.match(new URL(pg.url()).hash, new RegExp(`^#/r/${release}/map\\?(.*&)?with=ToyBase`));
});

await check("a neighbour of the revision it was built against: no names missing, its card attributed", async (pg) => {
  await serveLibraryAudits(pg, { base: "base-built" });
  const release = libJson("ladder", "audit.json").release;
  await pg.goto(`${libraryOrigin}/read/?audit=${encodeURIComponent(LADDER_HOST)}#/r/${release}/map?with=ToyBase&decl=ToyBase.double`);
  const panel = await openLibraries(pg);
  await panel.getByText("Its own map, of example/toy-base", { exact: false }).waitFor();
  assert.doesNotMatch(await panel.innerText(), /not found/);
  await pg.keyboard.press("Escape");
  const card = pg.locator(".map-card");
  await card.waitFor();
  const line = await card.locator("[data-outside-library]").textContent();
  assert.match(line, /In the map of ToyBase, example\/toy-base/);
  assert.match(line, new RegExp(builtOn().slice(0, 7)));
  assert.match(line, /carries none of this audit's claims or statuses/);
});

await check("a neighbour's map that fails to load leaves the page and this map standing", async (pg) => {
  await serveLibraryAudits(pg, { base: null });
  const release = libJson("ladder", "audit.json").release;
  await pg.goto(`${libraryOrigin}/read/?audit=${encodeURIComponent(LADDER_HOST)}#/r/${release}/map?with=ToyBase`);
  const panel = await openLibraries(pg);
  await panel.getByText("The map of ToyBase could not be shown", { exact: false }).waitFor();
  assert.equal(await pg.locator(".map-canvas").count(), 1);
  await pg.goto(`${libraryOrigin}/papers/toy-ladder/`);
  await pg.locator(".wrap [data-builds-on] a").waitFor({ state: "attached" });
});

await check("the page of related maps lists each map with its own audit", async (pg) => {
  await serveLibraryAudits(pg);
  await pg.goto(`${libraryOrigin}/maps/`);
  const items = pg.locator("li[data-map]");
  assert.equal(await items.count(), 2);
  const text = (await pg.locator("main").innerText()).replace(/\s+/g, " ");
  assert.match(text, /A\. Author's audit of example\/toy-ladder/);
  assert.match(text, /B\. Author's audit of example\/toy-base/);
  assert.match(text, /nothing is counted across them/);
  assert.ok(await pg.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  await Promise.all([pg.waitForURL(/with=ToyBase/), pg.getByRole("link", { name: "with what it builds on: ToyBase" }).click()]);
  await pg.locator(".map-canvas, .table-pane").first().waitFor();
});

const plain = pages.find((p) => !audited(p) && p.index.claims.length);
await check(`a paper with no audit (${plain?.slug})`, async (pg) => {
  assert.ok(plain, "no listed paper without an audit has statements found in its PDF");
  await pg.goto(`${origin}/papers/${plain.slug}/`);
  await pg.waitForSelector("nav.toc li");
  assert.equal(await pg.locator(".reader-layout > nav.toc li").count(), plain.index.claims.length);
  // Formalisations, a dialog opened from its button, says that no audit is published.
  await pg.locator(".reader-tools button", { hasText: "Formalisations" }).click();
  assert.match(await pg.locator(".info-dialog[open] .info-body").textContent(), /No claim-level audit is published yet/);
  await pg.getByRole("button", { name: "Close formalisations" }).click();
  // Without an audit nothing says what Lean establishes.
  assert.doesNotMatch(await pg.locator(".reader-layout > nav.toc").innerHTML(), /st-(proved|accepted)/);
});

for (const dir of fs.readdirSync(fixtures).filter((d) => fs.existsSync(path.join(fixtures, d, "audit.json")))) {
  await check(`an audit exported by an older version (${dir})`, async (pg) => {
    const index = JSON.parse(fs.readFileSync(path.join(fixtures, dir, "data", "index.json")));
    await pg.goto(`${origin}/read/?audit=${encodeURIComponent(`${origin}/fixtures/${dir}/`)}`);
    await pg.waitForSelector("main.state");
    assert.match(await pg.locator("main.state").textContent(), /rebuild the audit/i);
    assert.equal(await pg.locator(".reader-layout > nav.toc li").count(), 0);

  });
}

const demo = fs.readFileSync(path.join(site, "demo", "index.html"), "utf8");
await check("the demo page opens the toy audit in the site's reader", async () => {
  assert.match(demo, /location\.replace\("\.\.\/read\/\?audit="/);
});

await check("arXiv addresses find the same local listing without external requests", async (pg) => {
  let calls = 0;
  await pg.route("https://api.openalex.org/**", (r) => { calls++; return r.fulfill({ json: { results: [] } }); });
  await pg.goto(`${origin}/papers/`);
  const row = pg.locator("#listed > li[data-paper^='arxiv:']").first();
  const id = (await row.getAttribute("data-paper")).slice(6);
  for (const value of [id, `arxiv:${id}v2`, `https://arxiv.org/abs/${id}v3`, `https://arxiv.org/pdf/${id}v2.pdf`]) {
    await pg.getByRole("searchbox", { name: "Search papers" }).fill(value);
    assert.equal(await pg.locator("#listed > li:visible").count(), 1);
    assert.equal(await pg.locator("#listed > li:visible").getAttribute("data-paper"), `arxiv:${id}`);
  }
  assert.equal(calls, 0);
});

await check("catalogue filters, external errors and delayed results remain distinct", async (pg) => {
  let finish, started;
  const requested = new Promise((resolve) => started = resolve);
  await pg.route("https://api.openalex.org/**", async (r) => {
    if (r.request().url().includes("delayed")) { started(); await new Promise((resolve) => finish = resolve); try { await r.fulfill({ json: { results: [{ display_name: "Obsolete result", ids: { openalex: "https://openalex.org/W1" } }] } }); } catch {} }
    else await r.fulfill({ status: 503 });
  });
  await pg.goto(`${origin}/papers/`);
  await pg.getByRole("button", { name: "Published audits", exact: true }).click();
  assert.ok((await pg.locator("#listed > li:visible").evaluateAll((es) => es.map((e) => e.dataset.level))).every((v) => v === "audits"));
  await pg.getByRole("button", { name: "All", exact: true }).click();
  const query = pg.getByRole("searchbox", { name: "Search papers" });
  await query.fill("missing example");
  assert.match(await pg.locator("#search-status").textContent(), /No listed papers/);
  await pg.getByRole("button", { name: "Search other papers" }).click();
  await pg.getByRole("button", { name: "Retry external search" }).waitFor();
  await query.fill("delayed"); await pg.getByRole("button", { name: "Search other papers" }).click();
  await pg.waitForFunction(() => document.querySelector("#found").textContent.includes("Searching"));
  await requested;
  await query.fill(""); finish();
  await pg.waitForLoadState("networkidle");
  assert.equal(await pg.locator("#found").textContent(), "");
  assert.ok(await pg.locator("#listed > li:visible").count());
  await pg.setViewportSize({ width: 320, height: 900 });
  assert.ok(await pg.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  if (process.env.SHOTS) { fs.mkdirSync(process.env.SHOTS, { recursive: true }); await pg.screenshot({ path: path.join(process.env.SHOTS, "catalogue-320.png"), fullPage: true }); }
});

for (const width of [1360, 390, 320]) await check(`homepage layout and preview at ${width}px`, async (pg) => {
  await pg.setViewportSize({ width, height: 900 }); await pg.goto(origin + "/");
  await pg.locator(".preview img").waitFor();
  await pg.waitForLoadState("networkidle");
  assert.equal(await pg.locator(".preview img").evaluate((i) => i.complete && i.naturalWidth > 0), true);
  assert.ok(await pg.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  if (width < 700) assert.match(await pg.locator(".preview img").evaluate((i) => i.currentSrc), /mobile/);
  if (process.env.SHOTS) { fs.mkdirSync(process.env.SHOTS, { recursive: true }); await pg.screenshot({ path: path.join(process.env.SHOTS, `homepage-${width}.png`), fullPage: true }); }
});

await browser.close();
server.close();
versionedServer.close();
oneServer.close();
summarisedServer.close();
mappedServer.close();
libraryServer.close();
fs.rmSync(library_site, { recursive: true, force: true });
fs.rmSync(mapped_site, { recursive: true, force: true });
fs.rmSync(versioned_site, { recursive: true, force: true });
fs.rmSync(one_site, { recursive: true, force: true });
fs.rmSync(summarised_site, { recursive: true, force: true });
fs.rmSync(synthetic, { recursive: true, force: true });
fs.rmSync(audited_site, { recursive: true, force: true });
if (failures) {
  console.log(`${failures} failure(s)`);
  process.exit(1);
}
console.log("all site tests passed");
