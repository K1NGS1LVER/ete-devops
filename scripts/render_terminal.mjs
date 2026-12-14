#!/usr/bin/env node
// Render recorded PTY ANSI streams (evidence/<part>/pty/*.ansi) into terminal PNGs using
// xterm.js inside Playwright. One image per logical chunk, split at shell prompts so no
// screenshot starts in the middle of a command's output.
//
// Usage: node scripts/render_terminal.mjs <part>   e.g. node scripts/render_terminal.mjs part1a
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { createRequire } from "module";

const require = createRequire(import.meta.url);
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const { chromium } = require("/Users/dan/projects/devops-5tri/lab5_kubernetes_pod/node_modules/playwright");

const ROOT = path.resolve(__dirname, "..");
const PART = process.argv[2] || "part1a";
const EVIDENCE = path.join(ROOT, "evidence", PART);
const SHOT_DIR = path.join(EVIDENCE, "screenshots");
const XTERM_JS = "/Users/dan/projects/devops-5tri/cia2-test2-submitted/tools/vendor/xterm/lib/xterm.js";
const XTERM_CSS = "/Users/dan/projects/devops-5tri/cia2-test2-submitted/tools/vendor/xterm/css/xterm.css";
const COLS = 116;

// Prompt marker identical to common.py: bold green "dan@MacBook-Pro".
const PROMPT = "\x1b[1;32mdan@MacBook-Pro\x1b[0m";

function splitByPrompt(raw, maxApproxLines = 34) {
  const segments = raw.split(new RegExp(`(?=${PROMPT.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`, "g")).filter(Boolean);
  const chunks = [];
  let current = "";
  let currentLines = 0;
  for (const seg of segments) {
    const segLines = seg.split(/\r?\n/).length + Math.ceil(seg.length / 240);
    if (current && currentLines + segLines > maxApproxLines) {
      chunks.push(current);
      current = seg;
      currentLines = segLines;
    } else {
      current += seg;
      currentLines += segLines;
    }
  }
  if (current) chunks.push(current);
  return chunks;
}

async function renderChunk(page, ansiData, titleText, outPath) {
  const xtermCss = fs.readFileSync(XTERM_CSS, "utf8");
  const xtermJs = fs.readFileSync(XTERM_JS, "utf8");
  const html = `<!DOCTYPE html><html><head><meta charset="utf-8"/><style>
${xtermCss}
* { box-sizing: border-box; margin: 0; padding: 0; }
body { background:#ffffff; padding:16px; font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI",sans-serif; }
.window { display:inline-block; background:#0d1117; border-radius:12px; border:1px solid #30363d; box-shadow:0 12px 32px rgba(2,6,23,.28); overflow:hidden; }
.titlebar { height:34px; background:#161b22; border-bottom:1px solid #21262d; display:flex; align-items:center; padding:0 14px; position:relative; }
.dots { display:flex; gap:7px; } .dot { width:11px; height:11px; border-radius:50%; }
.dot.red{background:#ff5f56}.dot.yel{background:#ffbd2e}.dot.grn{background:#27c93f}
.title { position:absolute; left:50%; transform:translateX(-50%); color:#8b949e; font-size:12px; font-weight:500; white-space:nowrap; }
.term-wrap { padding:12px 14px 14px 14px; background:#0d1117; }
.xterm-viewport { overflow:hidden !important; }
</style></head><body>
<div class="window" id="win">
  <div class="titlebar"><div class="dots"><span class="dot red"></span><span class="dot yel"></span><span class="dot grn"></span></div><div class="title" id="win-title"></div></div>
  <div class="term-wrap"><div id="terminal"></div></div>
</div>
<script>${xtermJs}</script>
<script>
window.renderAnsi = async function(ansi, title) {
  document.getElementById("win-title").textContent = title;
  const cols = ${COLS};
  const probeEl = document.createElement("div");
  probeEl.style.visibility = "hidden";
  document.body.appendChild(probeEl);
  const probe = new Terminal({ cols, rows: 300, scrollback: 3000, convertEol: false });
  probe.open(probeEl);
  await new Promise((r) => probe.write(ansi, r));
  const buf = probe.buffer.active;
  let lastRow = 0;
  for (let i = 0; i < buf.length; i++) {
    const line = buf.getLine(i);
    if (line && line.translateToString(true).trim().length > 0) lastRow = i;
  }
  const actualRows = Math.max(8, Math.min(72, lastRow + 2));
  probe.dispose(); probeEl.remove();
  const term = new Terminal({
    cols, rows: actualRows, scrollback: 0, convertEol: false, cursorBlink: false,
    cursorStyle: "bar", cursorInactiveStyle: "none",
    fontFamily: '"SF Mono", Menlo, Monaco, "Cascadia Mono", Consolas, monospace',
    fontSize: 13, lineHeight: 1.24,
    theme: { background:"#0d1117", foreground:"#e6edf3", cursor:"#0d1117",
      black:"#484f58", red:"#ff7b72", green:"#3fb950", yellow:"#d29922", blue:"#58a6ff",
      magenta:"#bc8cff", cyan:"#39c5cf", white:"#b1bac4",
      brightBlack:"#6e7681", brightRed:"#ffa198", brightGreen:"#56d364", brightYellow:"#e3b341",
      brightBlue:"#79c0ff", brightMagenta:"#d2a8ff", brightCyan:"#56d4dd", brightWhite:"#f0f6fc" }
  });
  term.open(document.getElementById("terminal"));
  await new Promise((r) => term.write(ansi, r));
  await new Promise((r) => setTimeout(r, 80));
  return actualRows;
};
</script></body></html>`;
  await page.setContent(html, { waitUntil: "load" });
  const rows = await page.evaluate(({ ansi, title }) => window.renderAnsi(ansi, title), { ansi: ansiData, title: titleText });
  await page.locator("#win").screenshot({ path: outPath });
  return rows;
}

(async () => {
  const sessionsPath = path.join(EVIDENCE, "sessions.json");
  if (!fs.existsSync(sessionsPath)) {
    console.error(`No sessions file at ${sessionsPath}. Run the Python runner first.`);
    process.exit(1);
  }
  fs.mkdirSync(SHOT_DIR, { recursive: true });
  const sessions = JSON.parse(fs.readFileSync(sessionsPath, "utf8"));
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 2000 }, deviceScaleFactor: 2 });
  const page = await context.newPage();

  for (const sec of sessions) {
    const ansiRaw = fs.readFileSync(path.join(ROOT, sec.ptyFile), "utf8");
    const chunks = splitByPrompt(ansiRaw, 34);
    sec.terminalScreenshots = [];
    for (let idx = 0; idx < chunks.length; idx++) {
      const suffix = chunks.length > 1 ? `_p${idx + 1}` : "";
      const outName = `${sec.id}${suffix}.png`;
      const outPath = path.join(SHOT_DIR, outName);
      const title = `ete — zsh — ${COLS}×${chunks.length > 1 ? 46 : 40}`;
      const rows = await renderChunk(page, chunks[idx], title, outPath);
      console.log(`Rendered ${outName} (${rows} rows)`);
      sec.terminalScreenshots.push(path.relative(ROOT, outPath));
    }
  }
  fs.writeFileSync(path.join(EVIDENCE, "sessions_rendered.json"), JSON.stringify(sessions, null, 2));
  await browser.close();
  console.log("All terminal screenshots rendered.");
})();
