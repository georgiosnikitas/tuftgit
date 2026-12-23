// Runs a MicroPython snippet in the Badgeware WASM runtime (with the Tuftgit app
// files installed) and prints its stdout; saves the framebuffer to out/exec.png.
//   node exec.mjs snippet.py [seconds]
import { chromium } from "playwright";
import { readFile } from "node:fs/promises";
import { startServer, appFiles, shoot } from "./device.mjs";

const [file, seconds = "5"] = process.argv.slice(2);
const program = await readFile(file, "utf8");
const server = await startServer();
const browser = await chromium.launch({ args: ["--enable-features=WebAssemblyJSPromiseIntegration"] });
try {
  const page = await browser.newPage({ viewport: { width: 320, height: 240 } });
  await page.goto("http://127.0.0.1:4319/harness/");
  await page.waitForFunction(() => window.harness?.ready, null, { timeout: 60000 });
  const files = await appFiles();
  await page.evaluate(({ program, files }) => window.harness.run(program, files), { program, files });
  const deadline = Date.now() + Number(seconds) * 1000;
  while (Date.now() < deadline) {
    const done = await page.evaluate(() => window.harness.stdout.some((line) => line.includes("@@DONE")));
    if (done) break;
    await page.waitForTimeout(100);
  }
  await page.waitForTimeout(300);
  console.log(await page.evaluate(() => window.harness.stdout.join("\n")));
  await shoot(page, new URL("./out/exec.png", import.meta.url).pathname);
} finally {
  await browser.close();
  server.close();
}
