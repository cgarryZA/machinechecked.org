// Screenshots of the demo reader for the landing page (site/preview-*.webp), light and dark,
// taken with headless Chromium. The reader is the site's own (`_site/read`, after
// `python scripts/build.py`; set READER to use another), showing the data of an exported audit
// (`machinechecked export`, with or without --data-only; the demo is the toy paper's).
//
//   npm install --no-save playwright@1.56.1
//   node scripts/site_preview.mjs <audit dir> <out dir>
//
// Set CHROMIUM to a browser binary if Playwright has none, and CLAIM to the claim to open.
// Convert the screenshots to WebP with Pillow:
//   python3 -c "from PIL import Image as I; [I.open(f'preview-{s}.png').convert('RGB')
//     .save(f'site/preview-{s}.webp', quality=82, method=6) for s in ('light', 'dark', 'mobile-light', 'mobile-dark')]"
//
// With --map, the landing page's pictures of a map instead (site/preview-map-*.webp): the map of
// the audit site/map-preview.json names, made by MachineChecked's image command in the map's
// presentation view (the map and its caption, no controls), dark and light, at the desktop and
// phone sizes that file gives. The audit is read from its address (or from a local copy of its
// export, --audit-dir), and must list a map naming its own release and commit. The script writes
// the four WebP pictures and records what they show (`made`) in map-preview.json in <out dir>
// (default site/). It needs the installed MachineChecked (PYTHON names the Python that has it),
// Chrome or Chromium (CHROMIUM), Pillow, and the built site's reader:
//
//   node scripts/site_preview.mjs --map [--audit-dir DIR] [--out DIR]
import { chromium } from "playwright";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";

if (process.argv[2] === "--map") {
  await mapPictures(process.argv.slice(3));
  process.exit(0);
}

const [audit, out] = process.argv.slice(2);
const reader = path.resolve(process.env.READER || "_site/read");
if (!audit || !out || !fs.existsSync(path.join(reader, "index.html"))) {
  console.error("usage: node scripts/site_preview.mjs <audit dir> <out dir> (build the site first, or set READER)");
  process.exit(2);
}
const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css",
  ".json": "application/json", ".pdf": "application/pdf", ".svg": "image/svg+xml",
  ".woff2": "font/woff2", ".mjs": "text/javascript" };
// The reader at the root, with the audit's data beside it, as an export with its reader has it.
const server = http.createServer((req, res) => {
  const url = decodeURIComponent(req.url.split("?")[0]);
  const fromAudit = url.startsWith("/data/") || url === "/audit.json";
  let p = path.join(fromAudit ? audit : reader, url);
  if (fs.existsSync(p) && fs.statSync(p).isDirectory()) p = path.join(p, "index.html");
  if (!fs.existsSync(p)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "content-type": types[path.extname(p)] || "application/octet-stream" });
  fs.createReadStream(p).pipe(res);
}).listen(0);
const port = server.address().port;
const index = JSON.parse(fs.readFileSync(path.join(audit, "data", "index.json")));
const claim = process.env.CLAIM || "T:thm:even-add";
const paper = index.papers[0].id;
const url = `http://127.0.0.1:${port}/#/r/${encodeURIComponent(index.release)}/read/` +
  `${encodeURIComponent(paper)}/${encodeURIComponent(claim)}`;

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined });
fs.mkdirSync(out, { recursive: true });
for (const width of [1360, 390]) for (const scheme of ["light", "dark"]) {
  const page = await browser.newPage({ viewport: { width, height: width < 500 ? 900 : 620 },
    deviceScaleFactor: 2, colorScheme: scheme });
  await page.goto(url);
  await page.locator(".exact pre").waitFor();
  await page.waitForLoadState("networkidle");
  await page.evaluate(() => document.fonts.ready);
  // The phone screenshot frames the comparison, under whichever class the pinned reader gives it.
  const target = width < 500 ? page.locator(".cmp, .comparison-grid").first() : page;
  await target.screenshot({ path: path.join(out, `preview-${width < 500 ? "mobile-" : ""}${scheme}.png`) });
  await page.close();
}
await browser.close();
server.close();

// The landing page's pictures of the map of the audit site/map-preview.json names.
async function mapPictures(args) {
  const { spawnSync } = await import("node:child_process");
  const os = await import("node:os");
  const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
  const opt = (name) => { const k = args.indexOf(name); return k >= 0 ? args[k + 1] : null; };
  const out = path.resolve(opt("--out") || path.join(root, "site"));
  const local = opt("--audit-dir") && path.resolve(opt("--audit-dir"));
  const python = process.env.PYTHON || "python3";
  const reader = path.resolve(process.env.READER || "_site/read");
  if (!fs.existsSync(path.join(reader, "index.html"))) throw new Error(`${reader}: no built reader (build the site first, or set READER)`);
  const cfg = JSON.parse(fs.readFileSync(path.join(out, "map-preview.json"), "utf8"));
  // The registry must list the audit: the section is shown only while it does.
  const listed = fs.readdirSync(path.join(root, "registry", "papers")).map((f) => JSON.parse(fs.readFileSync(path.join(root, "registry", "papers", f), "utf8")))
    .find((p) => p.id === cfg.paper);
  const entry = (listed?.formalisations || []).filter((f) => f.repository.toLowerCase() === cfg.repository.toLowerCase())
    .flatMap((f) => f.audits || []).find((a) => a.url.replace(/\/$/, "") === cfg.audit.replace(/\/$/, ""));
  if (!entry && !local) throw new Error(`the registry does not list ${cfg.audit} for ${cfg.paper}`);
  // The audit's files the map needs, read as data, each inside the audit's directory.
  const base = cfg.audit.replace(/\/?$/, "/");
  const read = async (rel) => {
    const u = new URL(rel, base);
    if (!u.href.startsWith(base)) throw new Error(`${rel}: outside the audit's directory`);
    if (local) return fs.readFileSync(path.join(local, u.href.slice(base.length)));
    const r = await fetch(u);
    if (!r.ok) throw new Error(`${u}: ${r.status}`);
    return Buffer.from(await r.arrayBuffer());
  };
  const work = fs.mkdtempSync(path.join(os.tmpdir(), "mc-map-preview-"));
  fs.cpSync(reader, work, { recursive: true });
  const keep = async (rel) => {
    const raw = await read(rel);
    fs.mkdirSync(path.dirname(path.join(work, rel)), { recursive: true });
    fs.writeFileSync(path.join(work, rel), raw);
    return JSON.parse(raw);
  };
  const descriptor = JSON.parse(await read("audit.json"));
  if (!descriptor.map) throw new Error(`${base}audit.json lists no map: rebuild the audit with a release that exports one`);
  const index = await keep(descriptor.data);
  const atlas = await keep(descriptor.map.data);
  const text = atlas.text ? await keep(atlas.text) : null;
  for (const rel of atlas.form === "split" ? [atlas.parts.columns, ...atlas.parts.names, atlas.parts.uses, atlas.parts.used_by, ...(text?.files || [])] : []) await keep(rel);
  const commit = descriptor.formalisation.commit;
  if (index.release !== descriptor.release || atlas.release !== descriptor.release || descriptor.map.release !== descriptor.release)
    throw new Error("the map names another release than its audit");
  if (atlas.project?.commit !== commit) throw new Error("the map names another project commit than its audit");
  if ((atlas.project?.repository || cfg.repository).toLowerCase() !== cfg.repository.toLowerCase() ||
      descriptor.formalisation.repository.toLowerCase() !== cfg.repository.toLowerCase())
    throw new Error("the map names another repository than map-preview.json");
  // The four pictures, by the tool's image command, then as WebP.
  const sizes = { "": cfg.sizes.desktop, "mobile-": cfg.sizes.mobile };
  for (const [prefix, [width, height]] of Object.entries(sizes)) for (const theme of ["dark", "light"]) {
    const png = path.join(work, `map-${prefix}${theme}.png`);
    const made = spawnSync(python, ["-m", "prooflens", "image", "--site", work, "--out", png, "--theme", theme,
      "--width", String(width), "--height", String(height), "--scale", "2"], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
    if (made.status !== 0) throw new Error(`machinechecked image: ${made.stdout}${made.stderr}`);
    const webp = path.join(work, cfg.images[`${prefix}${theme}`]);
    const conv = spawnSync(python, ["-c", "import sys; from PIL import Image; Image.open(sys.argv[1]).convert('RGB').save(sys.argv[2], quality=82, method=6)", png, webp], { encoding: "utf8" });
    if (conv.status !== 0) throw new Error(`converting to WebP (needs Pillow): ${conv.stderr}`);
  }
  // The two looks must differ: a command that ignored the theme would give one picture twice.
  for (const prefix of Object.keys(sizes)) {
    const [dark, light] = ["dark", "light"].map((t) => fs.readFileSync(path.join(work, cfg.images[`${prefix}${t}`])));
    if (dark.equals(light)) throw new Error(`the ${prefix ? "phone" : "desktop"} pictures are the same in the dark and the light look`);
  }
  for (const name of Object.values(cfg.images)) {
    fs.copyFileSync(path.join(work, name), path.join(out, name));
    console.log(`wrote ${path.join(out, name)}`);
  }
  const mr = atlas.main_results || {};
  cfg.made = {
    release: descriptor.release, commit, repository: descriptor.formalisation.repository,
    project: atlas.project?.name || null, layout: atlas.layout?.version || null,
    tool: atlas.tool?.version || null, declarations: descriptor.map.declarations,
    dependencies: descriptor.map.dependencies,
    main_results: mr.basis === "saved" ? `the main results ${mr.by || mr.reviewer || "its auditor"} saved` : (mr.rule || null),
  };
  fs.writeFileSync(path.join(out, "map-preview.json"), JSON.stringify(cfg, null, 1) + "\n");
  fs.rmSync(work, { recursive: true, force: true });
  console.log(`recorded what the pictures show in ${path.join(out, "map-preview.json")}`);
}
