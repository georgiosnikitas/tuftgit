// Builds tuftgit/assets/bmc-logo.png from simulator/bmc-logo.svg: the Buy Me a
// Coffee logo as Chromium paints it at the simulator's two sizes, side by side on
// a transparent strip. x 0-18 holds the 19x27 coffee-screen logo, x 19-28 the
// 10x14 menu-row logo (top-aligned).
//
//   node make_logo.mjs
//
// Playwright may split the image data over several IDAT chunks, which the
// badge's PNG decoder cannot read, so they are merged into one.
import { chromium } from "playwright";
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { crc32 } from "node:zlib";

const here = path.dirname(fileURLToPath(import.meta.url));
const source = path.resolve(here, "../simulator/bmc-logo.svg");
const target = path.resolve(here, "../tuftgit/assets/bmc-logo.png");
const SIGNATURE = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

function chunk(kind, body) {
  const head = Buffer.alloc(8);
  head.writeUInt32BE(body.length, 0);
  head.write(kind, 4, "latin1");
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(Buffer.concat([head.subarray(4), body])) >>> 0, 0);
  return Buffer.concat([head, body, crc]);
}

function singleIdat(png) {
  const kept = [];
  const data = [];
  for (let pos = SIGNATURE.length; pos < png.length;) {
    const length = png.readUInt32BE(pos);
    const kind = png.toString("latin1", pos + 4, pos + 8);
    const body = png.subarray(pos + 8, pos + 8 + length);
    if (kind === "IDAT") data.push(body);
    else if (kind === "IHDR" || kind === "IEND") kept.push([kind, body]);
    if (kind === "IEND" && data.length) kept.splice(kept.length - 1, 0, ["IDAT", Buffer.concat(data)]);
    pos += 12 + length;
  }
  return Buffer.concat([SIGNATURE, ...kept.map(([kind, body]) => chunk(kind, body))]);
}

const svg = (await readFile(source)).toString("base64");
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 64, height: 64 }, deviceScaleFactor: 1 });
  await page.setContent(`<!doctype html><style>*{margin:0}body{background:transparent}
    img{position:absolute;top:0;display:block}</style>
    <img style="left:0;width:19px;height:27px" src="data:image/svg+xml;base64,${svg}">
    <img style="left:19px;width:10px;height:14px" src="data:image/svg+xml;base64,${svg}">`);
  await page.evaluate(() => Promise.all([...document.images].map((image) => image.decode())));
  const png = await page.screenshot({ clip: { x: 0, y: 0, width: 29, height: 27 }, omitBackground: true });
  await writeFile(target, singleIdat(png));
  console.log(`wrote ${path.relative(process.cwd(), target)}`);
} finally {
  await browser.close();
}
