const { chromium } = require("C:/Repos/hexgenie-city/node_modules/playwright");
const assert = require("node:assert/strict");
const html = require("node:fs").readFileSync(0, "utf8");
(async () => {
  const browser = await chromium.launch({ args: ["--disable-background-networking"] });
  try {
    const page = await browser.newPage({ offline: true, serviceWorkers: "block", javaScriptEnabled: false });
    let attempts = 0;
    await page.route("**/*", route => { attempts++; return route.abort(); });
    await page.setContent(html, { waitUntil: "load" });
    assert.equal(await page.locator("section").count(), 5);
    assert.equal(attempts, 0);
    console.log(JSON.stringify({chromium: browser.version(), sections: 5, blockedRequests: attempts}));
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
