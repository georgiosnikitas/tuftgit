// Runs the Tuftgit Tufty app inside the official Badgeware WASM runtime (the
// same MicroPython + picovector build as the online simulator) and captures the
// 320x240 framebuffer, so it can be compared with the browser simulator.
//
//   node device.mjs <name> [key ...]      keys: a b c up down home, wait:<ms>,
//                                         hold:<key>:<ms>, theme:latte
//
// Writes out/dev-<name>.png. The app's files come from ../tuftgit and are
// installed at /system/apps/tuftgit; harness shims replace the firmware modules
// the WASM build lacks (fetch, wifi, secrets). Network calls go through /proxy,
// which adds the GitHub token server-side (from `gh auth token`).
import { chromium } from "playwright";
import { createServer } from "node:http";
import { execFileSync } from "node:child_process";
import { readFile, readdir, stat, mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { FIXED_NOW, FIXED_BATTERY } from "./reference.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const appRoot = path.resolve(here, "../tuftgit");
const runtime = path.join(here, ".cache/bwsim");
const port = Number(process.env.TUFTGIT_DEVICE_PORT || 4319);
const allowedHosts = new Set(["api.github.com", "github.com", "avatars.githubusercontent.com"]);
const mime = { ".js": "text/javascript", ".mjs": "text/javascript", ".wasm": "application/wasm",
  ".json": "application/json", ".html": "text/html; charset=utf-8" };
export const BUTTONS = { a: 0x10, b: 0x08, c: 0x04, up: 0x02, down: 0x01, home: 0x20 };

let token;
function githubToken() {
  token ??= process.env.GITHUB_TOKEN || execFileSync("gh", ["auth", "token"], { encoding: "utf8" }).trim();
  return token;
}

async function proxy(req, res, target) {
  const slash = target.indexOf("/");
  const host = slash < 0 ? target : target.slice(0, slash);
  const rest = slash < 0 ? "/" : target.slice(slash);
  const reply = (body) => { res.writeHead(200, { "content-type": "application/json" }); res.end(JSON.stringify(body)); };
  if (!allowedHosts.has(host)) return reply({ error: `Host ${host} is not allowed` });
  const headers = {};
  for (const [name, value] of Object.entries(req.headers)) {
    if (!name.startsWith("x-fwd-")) continue;
    const key = name.slice(6);
    if (key === "connection") continue;
    headers[key] = key === "authorization" ? value.replace("harness", githubToken()) : value;
  }
  const chunks = [];
  for await (const chunk of req) chunks.push(chunk);
  try {
    const response = await fetch(`https://${host}${rest}`, {
      method: req.method, headers, redirect: "manual", signal: AbortSignal.timeout(60000),
      body: ["GET", "HEAD"].includes(req.method) ? undefined : Buffer.concat(chunks)
    });
    const body = Buffer.from(await response.arrayBuffer());
    const kept = {};
    for (const name of ["content-type", "location", "date", "x-ratelimit-remaining", "x-ratelimit-reset", "link"]) {
      const value = response.headers.get(name);
      if (value !== null) kept[name.replace(/(^|-)\w/g, (s) => s.toUpperCase())] = value;
    }
    // Size of the raw header block, so the shim can apply the firmware's limit.
    let headerBytes = `HTTP/1.1 ${response.status} ${response.statusText}\r\n`.length;
    for (const [name, value] of response.headers) if (name !== "set-cookie") headerBytes += `${name}: ${value}\r\n`.length;
    for (const cookie of response.headers.getSetCookie?.() ?? []) headerBytes += `set-cookie: ${cookie}\r\n`.length;
    reply({ status: response.status, headers: kept, headerBytes, body: body.toString("base64") });
  } catch (error) {
    reply({ error: error.message });
  }
}

export function startServer() {
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, `http://127.0.0.1:${port}`);
    try {
      if (url.pathname.startsWith("/proxy/")) return await proxy(req, res, req.url.slice(7));
      let file;
      if (url.pathname.startsWith("/bwsim/")) file = path.join(runtime, decodeURIComponent(url.pathname.slice(7)));
      else if (url.pathname === "/harness/") file = path.join(here, "harness/index.html");
      if (!file || !file.startsWith(here)) { res.writeHead(404); return res.end(); }
      const data = await readFile(file);
      res.writeHead(200, { "content-type": mime[path.extname(file)] || "application/octet-stream",
        "cross-origin-opener-policy": "same-origin", "cross-origin-embedder-policy": "require-corp" });
      res.end(data);
    } catch {
      res.writeHead(404); res.end();
    }
  });
  return new Promise((resolve) => server.listen(port, "127.0.0.1", () => resolve(server)));
}

async function walk(dir, base = dir) {
  const out = [];
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    if (entry.name.startsWith(".") || entry.name === "__pycache__") continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...await walk(full, base));
    else out.push(path.relative(base, full));
  }
  return out;
}

export async function appFiles(extra = {}) {
  const files = [];
  for (const rel of await walk(appRoot)) {
    files.push({ name: `/system/apps/tuftgit/${rel.split(path.sep).join("/")}`,
      base64: (await readFile(path.join(appRoot, rel))).toString("base64") });
  }
  const shims = path.join(here, "harness/shims");
  for (const rel of await readdir(shims)) {
    files.push({ name: `/${rel}`, base64: (await readFile(path.join(shims, rel))).toString("base64") });
  }
  const probe = [
    "# Generated by device.mjs: fixed clock and battery, plus an idle marker.",
    `NOW = ${Math.floor(Date.parse(FIXED_NOW) / 1000)}`,
    `BATTERY = ${Math.round(FIXED_BATTERY * 100)}`,
    `THEME = ${JSON.stringify(extra.theme || "")}`,
    "def idle(seq):",
    "    print('@@IDLE', seq)",
    ""
  ].join("\n");
  files.push({ name: "/tuftgit_probe.py", base64: Buffer.from(probe).toString("base64") });
  return files;
}

export async function openDevice(browser, options = {}) {
  const page = await browser.newPage({ viewport: { width: 320, height: 240 }, deviceScaleFactor: 1 });
  page.on("pageerror", (error) => console.error("page error:", error.message));
  await page.goto(`http://127.0.0.1:${port}/harness/`);
  await page.waitForFunction(() => window.harness?.ready, null, { timeout: 60000 });
  const files = await appFiles(options);
  await page.evaluate(({ files }) => window.harness.run('launch("/system/apps/tuftgit")', files), { files });
  await waitIdle(page, -1);
  return page;
}

export async function lastIdle(page) {
  return page.evaluate(() => {
    const lines = window.harness.stdout.filter((line) => line.startsWith("@@IDLE"));
    return lines.length ? Number(lines.at(-1).split(" ")[1]) : -1;
  });
}

export async function waitIdle(page, after, timeout = 180000) {
  const started = Date.now();
  for (;;) {
    const state = await page.evaluate(() => ({
      idle: window.harness.stdout.filter((line) => line.startsWith("@@IDLE")).map((line) => Number(line.split(" ")[1])),
      errors: window.harness.stdout.filter((line) => /Traceback|Error/.test(line))
    }));
    if (state.idle.some((seq) => seq > after)) break;
    if (Date.now() - started > timeout) {
      const out = await page.evaluate(() => window.harness.stdout.join("\n"));
      throw new Error(`Timed out waiting for the app to settle.\n${out}`);
    }
    await page.waitForTimeout(50);
  }
  // Let the settled state reach the framebuffer.
  const frames = await page.evaluate(() => window.harness.frames);
  await page.waitForFunction((count) => window.harness.frames >= count + 2, frames, { timeout: 10000 });
}

export async function press(page, key) {
  if (key.startsWith("wait:")) return page.waitForTimeout(Number(key.slice(5)));
  let hold = 0;
  if (key.startsWith("hold:")) { [, key, hold] = key.split(":"); hold = Number(hold); }
  const before = await lastIdle(page);
  const frames = await page.evaluate(() => window.harness.frames);
  await page.evaluate((mask) => window.harness.buttons(mask), BUTTONS[key]);
  await page.waitForFunction((count) => window.harness.frames >= count + 3, frames, { timeout: 10000 });
  if (hold) await page.waitForTimeout(hold);
  await page.evaluate(() => window.harness.buttons(0));
  // Stay released for a human-length gap: the app ignores a press that follows
  // a release within its DEBOUNCE window as contact bounce.
  await page.waitForTimeout(80);
  await waitIdle(page, before);
}

export async function shoot(page, file) {
  await page.locator("#screen").screenshot({ path: file });
}

export async function stdout(page) {
  return page.evaluate(() => window.harness.stdout.join("\n"));
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const [name = "probe", ...rawKeys] = process.argv.slice(2);
  const theme = rawKeys.find((key) => key.startsWith("theme:"))?.slice(6);
  const keys = rawKeys.filter((key) => !key.startsWith("theme:"));
  const server = await startServer();
  const browser = await chromium.launch({ args: ["--enable-features=WebAssemblyJSPromiseIntegration"] });
  try {
    const page = await openDevice(browser, { theme });
    for (const key of keys) await press(page, key);
    await mkdir(path.join(here, "out"), { recursive: true });
    await shoot(page, path.join(here, "out", `dev-${name}.png`));
    if (process.env.TUFTGIT_STDOUT) console.log(await stdout(page));
    console.log(`dev-${name}: ${keys.join(" ")}`);
  } finally {
    await browser.close();
    server.close();
  }
}
