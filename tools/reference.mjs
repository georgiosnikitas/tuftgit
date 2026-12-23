// Captures the browser simulator as the visual and layout reference.
//
//   node reference.mjs <name> [key ...]
//
// Keys: a b c up down, wait:<ms>, theme:latte. The page is loaded as
// http://127.0.0.1:4317 (the origin the simulator requires) and every request is
// forwarded to the review copy started with sim-port.cjs (default :4318).
// Writes out/ref-<name>.png (320x240, 1x) and out/ref-<name>.json (element rects).
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const target = `http://127.0.0.1:${process.env.TUFTGIT_SIM_PORT || 4318}`;
const keyMap = { a: "a", b: "b", c: "c", up: "ArrowUp", down: "ArrowDown" };
// Both captures share one fixed wall clock, zone and battery level so the header
// and every date-derived value can be compared pixel for pixel.
export const FIXED_NOW = process.env.TUFTGIT_NOW || "2026-12-22T16:21:00Z";
export const FIXED_ZONE = "Europe/Athens";
export const FIXED_BATTERY = 0.8;

export async function openReference(browser) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1, timezoneId: FIXED_ZONE });
  await page.clock.setFixedTime(new Date(FIXED_NOW));
  await page.addInitScript((level) => {
    Object.defineProperty(Navigator.prototype, "getBattery", {
      configurable: true,
      value: () => Promise.resolve({ level, charging: false, addEventListener() {} })
    });
  }, FIXED_BATTERY);
  await page.route("http://127.0.0.1:4317/**", async (route) => {
    const url = route.request().url().replace("http://127.0.0.1:4317", target);
    const response = await route.fetch({ url, timeout: 120000 });
    await route.fulfill({ response });
  });
  await page.addInitScript(() => {
    document.addEventListener("DOMContentLoaded", () => {
      const style = document.createElement("style");
      // Pin the screen to an integer page origin: Chromium snaps boxes and glyphs
      // in page space, so a fractional offset would shift edges by a pixel.
      style.textContent = ".screen{transform:none!important;position:fixed!important;left:0!important;" +
        "top:0!important;z-index:2147483647!important}" +
        "*,*::before,*::after{animation-play-state:paused!important;caret-color:transparent!important}";
      document.head.append(style);
    });
  });
  await page.goto("http://127.0.0.1:4317/");
  await settle(page);
  return page;
}

export async function settle(page, timeout = 120000) {
  await page.waitForFunction(() => {
    const text = document.querySelector("#screen-body")?.textContent ?? "";
    return !/Loading from GitHub…|Loading contribution calendar…|Loading latest commit message…|Fetching your profile|Reading your configured/.test(text);
  }, null, { timeout, polling: 100 });
  await page.evaluate(() => Promise.all([...document.querySelectorAll("#screen img")].map((image) =>
    image.complete ? null : new Promise((resolve) => { image.onload = image.onerror = resolve; }))));
  await page.waitForTimeout(150);
}

export async function press(page, key) {
  if (key.startsWith("wait:")) return page.waitForTimeout(Number(key.slice(5)));
  if (key.startsWith("theme:")) {
    await page.evaluate((name) => setTheme(name), key.slice(6)); // eslint-disable-line no-undef
    return settle(page);
  }
  await page.keyboard.press(keyMap[key]);
  await settle(page);
}

export async function dump(page) {
  return page.evaluate(() => {
    const screen = document.querySelector("#screen").getBoundingClientRect();
    const body = document.querySelector("#screen-body");
    const elements = [];
    for (const element of document.querySelectorAll("#screen *")) {
      const rect = element.getBoundingClientRect();
      if (!rect.width && !rect.height) continue;
      const own = [...element.childNodes].filter((child) => child.nodeType === 3).map((child) => child.textContent).join("").trim();
      const style = getComputedStyle(element);
      elements.push({
        tag: element.tagName.toLowerCase(), cls: typeof element.className === "string" ? element.className : "",
        text: own || undefined,
        x: +(rect.left - screen.left).toFixed(2), y: +(rect.top - screen.top).toFixed(2),
        w: +rect.width.toFixed(2), h: +rect.height.toFixed(2),
        font: own ? `${style.fontWeight} ${style.fontSize}/${style.lineHeight} ${style.fontFamily.split(",")[0]}` : undefined,
        color: own ? style.color : undefined
      });
    }
    return { scrollTop: body.scrollTop, scrollHeight: body.scrollHeight, clientHeight: body.clientHeight,
      location: document.querySelector("#screen-location").textContent, elements };
  });
}

export async function shoot(page, file) {
  await page.locator("#screen").screenshot({ path: file, animations: "disabled" });
}

async function main() {
  const [name = "overview", ...keys] = process.argv.slice(2);
  const out = path.join(here, "out");
  await mkdir(out, { recursive: true });
  const browser = await chromium.launch();
  try {
    const page = await openReference(browser);
    for (const key of keys) await press(page, key);
    await shoot(page, path.join(out, `ref-${name}.png`));
    await writeFile(path.join(out, `ref-${name}.json`), JSON.stringify(await dump(page), null, 1));
    console.log(`ref-${name}: ${keys.join(" ") || "(start)"}`);
  } finally {
    await browser.close();
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) await main();
