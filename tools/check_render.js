// Opens built pages in a headless browser at phone size and checks they draw. Reads files only; changes nothing.
// Usage: node tools/check_render.js <repo dir> <out dir> <path> [<path> ...]   e.g. test/next/ test/trim/
// Serves the repo dir on a local port (the pages read their data files from it), then for each path:
//   - fails on any uncaught script error;
//   - fails if an element the page marked hidden is drawn anyway (the empty Athlone row of 2 Dec 2026);
//   - fails if no level card shows a reading within 20 s;
//   - saves a full-page phone screenshot to <out dir>.
const http = require("http"), fs = require("fs"), path = require("path");
const { chromium } = require("playwright");

const [repo, out, ...paths] = process.argv.slice(2);
const TYPES = { ".html": "text/html", ".json": "application/json", ".js": "text/javascript", ".ico": "image/x-icon" };
const server = http.createServer((req, res) => {
  let p = decodeURIComponent(req.url.split("?")[0]);
  if (p.endsWith("/")) p += "index.html";
  const f = path.join(path.resolve(repo), path.normalize(p));
  if (!f.startsWith(path.resolve(repo)) || !fs.existsSync(f)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "Content-Type": TYPES[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});

(async () => {
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = "http://127.0.0.1:" + server.address().port + "/";
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
  const fails = [];
  for (const p of paths) {
    const ctx = await browser.newContext({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true, serviceWorkers: "block" });
    const page = await ctx.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e.message || e)));
    await page.goto(base + p, { waitUntil: "load" });
    let reading = false;
    try {
      await page.waitForFunction(() => [...document.querySelectorAll(".reaches .st-level")].some((el) => /\d/.test(el.textContent)), null, { timeout: 20000 });
      reading = true;
    } catch (e) {}
    await page.waitForTimeout(1500);
    const shown = await page.evaluate(() => [...document.querySelectorAll("[hidden]")]
      .filter((el) => el.getAttribute("hidden") !== "until-found" && getComputedStyle(el).display !== "none")
      .map((el) => el.tagName.toLowerCase() + (el.id ? "#" + el.id : el.className ? "." + String(el.className).split(" ")[0] : "")));
    const shot = path.join(out, (p.replace(/\/+$/, "").replace(/\//g, "-") || "main") + ".png");
    await page.screenshot({ path: shot, fullPage: true });
    errors.forEach((e) => fails.push(p + ": script error: " + e));
    shown.forEach((s) => fails.push(p + ": marked hidden but drawn: " + s));
    if (!reading) fails.push(p + ": no level reading drawn within 20 s");
    console.log((errors.length || shown.length || !reading ? "FAIL " : "ok   ") + (p || "/") + "  screenshot " + shot);
    await ctx.close();
  }
  await browser.close();
  server.close();
  fails.forEach((f) => console.log("FAIL " + f));
  console.log(paths.length + " page(s) drawn, " + fails.length + " problem(s)");
  process.exit(fails.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
