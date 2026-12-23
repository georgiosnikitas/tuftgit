// Prints the selected row and scroll after each key: node walk.mjs key ...
import { chromium } from "playwright";
import { openReference, press } from "./reference.mjs";
const browser = await chromium.launch();
try {
  const page = await openReference(browser);
  for (const key of process.argv.slice(2)) {
    await press(page, key);
    console.log(key.padEnd(6), await page.evaluate(() => {
      const body = document.querySelector("#screen-body");
      const active = body.querySelector("[data-selected=true]");
      const title = active ? (active.querySelector("strong,h3,h2")?.textContent || active.textContent).trim().slice(0, 40) : "-";
      return `${document.querySelector("#screen-location").textContent} | ${title} | scroll ${body.scrollTop}`;
    }));
  }
} finally { await browser.close(); }
