#!/usr/bin/env node
import { createRequire } from "module";
import path from "path";
const require = createRequire(import.meta.url);
const { chromium } = require("/Users/dan/projects/devops-5tri/lab5_kubernetes_pod/node_modules/playwright");

const [, , url, outPath, displayUrl, authUser, authPass] = process.argv;
if (!url || !outPath) {
  console.error("Usage: node capture_browser.mjs <url> <outPath> [displayUrl] [authUser] [authPass]");
  process.exit(1);
}

function esc(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

(async () => {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({
    viewport: { width: 1120, height: 700 },
    deviceScaleFactor: 2,
    ...(authUser ? { httpCredentials: { username: authUser, password: authPass || "" } } : {}),
  });
  let page = await context.newPage();

  let pageTitle = displayUrl || url;
  try {
    await page.goto(url, { waitUntil: "networkidle", timeout: 10000 });
    await page.waitForTimeout(250);
    const t = await page.title();
    if (t && t.trim()) pageTitle = t.trim();
  } catch (err) {
    const errText = String(err && err.message ? err.message : err).split("\n")[0];
    const errCode = errText.includes("ERR_CONNECTION_REFUSED")
      ? "ERR_CONNECTION_REFUSED"
      : "ERR_CONNECTION_FAILED";
    pageTitle = displayUrl || url;
    await page.close();
    page = await context.newPage();
    await page.setContent(`<!DOCTYPE html>
<html>
<head><meta charset="utf-8" /></head>
<body style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#fff;color:#202124;margin:0;padding:80px 40px;">
  <div style="max-width:560px;margin:0 auto;">
    <div style="font-size:40px;color:#5f6368;margin-bottom:18px;">&#9888;</div>
    <h1 style="font-size:22px;font-weight:500;margin:0 0 12px 0;color:#202124;">This site can&rsquo;t be reached</h1>
    <p style="font-size:14px;color:#5f6368;margin:0 0 10px 0;"><strong>${esc(displayUrl || url)}</strong> refused to connect.</p>
    <p style="font-size:13px;color:#5f6368;margin:0 0 16px 0;">Try checking the container port and Kubernetes Service/Probe configuration.</p>
    <div style="font-size:11.5px;color:#5f6368;font-family:monospace;margin-bottom:22px;">${esc(errCode)}</div>
    <span style="display:inline-block;background:#1a73e8;color:#fff;font-size:13px;padding:7px 18px;border-radius:4px;">Reload</span>
  </div>
</body>
</html>`);
    await page.waitForTimeout(150);
  }

  // Fit viewport cleanly to content height (clamped between 420 and 820)
  const contentHeight = await page.evaluate(() => {
    const h = document.body ? document.body.scrollHeight : 500;
    return Math.max(380, Math.min(820, h + 20));
  });
  await page.setViewportSize({ width: 1120, height: contentHeight });
  const innerPngB64 = (await page.screenshot({ type: "png" })).toString("base64");

  // Frame inside a clean macOS Chrome browser shell showing the real address bar
  const framePage = await context.newPage();
  await framePage.setViewportSize({ width: 1160, height: contentHeight + 110 });
  const shownUrl = displayUrl || url;

  const frameHtml = `<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: #ffffff;
    padding: 10px;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", sans-serif;
  }
  .browser-win {
    width: 1120px;
    border-radius: 10px;
    border: 1px solid #cbd5e1;
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.14);
    overflow: hidden;
    background: #ffffff;
  }
  .tabbar {
    height: 36px;
    background: #dee1e6;
    display: flex;
    align-items: flex-end;
    padding: 0 12px;
    gap: 12px;
  }
  .dots {
    display: flex;
    gap: 7px;
    align-items: center;
    height: 36px;
  }
  .dot { width: 11px; height: 11px; border-radius: 50%; }
  .red { background: #ff5f56; }
  .yel { background: #ffbd2e; }
  .grn { background: #27c93f; }
  .tab {
    background: #ffffff;
    border-radius: 8px 8px 0 0;
    padding: 6px 14px;
    font-size: 12px;
    color: #1f2937;
    font-weight: 500;
    max-width: 340px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .navbar {
    height: 38px;
    background: #ffffff;
    border-bottom: 1px solid #e5e7eb;
    display: flex;
    align-items: center;
    padding: 0 12px;
    gap: 10px;
  }
  .nav-btns {
    color: #6b7280;
    font-size: 14px;
    letter-spacing: 4px;
    user-select: none;
  }
  .omnibox {
    flex: 1;
    background: #f1f3f4;
    border-radius: 16px;
    padding: 5px 14px;
    font-size: 12.5px;
    color: #1f2937;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", monospace;
  }
  .viewport-img {
    display: block;
    width: 1120px;
    height: auto;
  }
</style>
</head>
<body>
  <div class="browser-win" id="win">
    <div class="tabbar">
      <div class="dots">
        <span class="dot red"></span>
        <span class="dot yel"></span>
        <span class="dot grn"></span>
      </div>
      <div class="tab">${esc(pageTitle)}</div>
    </div>
    <div class="navbar">
      <div class="nav-btns">&#8592; &#8594; &#8635;</div>
      <div class="omnibox">${esc(shownUrl)}</div>
    </div>
    <img class="viewport-img" src="data:image/png;base64,${innerPngB64}" />
  </div>
</body>
</html>`;

  await framePage.setContent(frameHtml, { waitUntil: "load" });
  await framePage.locator("#win").screenshot({ path: path.resolve(outPath) });
  await browser.close();
  console.log(`Captured browser screenshot: ${outPath}`);
})();
