/**
 * Record a real demo clip of the console as CDP screencast frames.
 *
 * Usage (from frontend/):
 *   node scripts/demo-gif.mjs
 *
 * Frames + timestamps land in .tmp/demo-frames, then scripts/demo_media.py
 * encodes docs/screenshots/demo.mp4 and demo.gif with ffmpeg.
 */
import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";

import { chromium } from "playwright-core";

const BASE = process.env.TALLY_BASE ?? "http://127.0.0.1:8000";
const CHROME =
  process.env.CHROME_PATH ?? "C:/Program Files/Google/Chrome/Application/chrome.exe";
const OUT = path.resolve(process.cwd(), "..", ".tmp", "demo-frames");

async function main() {
  rmSync(OUT, { recursive: true, force: true });
  mkdirSync(OUT, { recursive: true });

  const browser = await chromium.launch({
    executablePath: CHROME,
    headless: true,
    args: ["--no-sandbox", "--disable-dev-shm-usage", "--hide-scrollbars"],
  });
  const context = await browser.newContext({
    viewport: { width: 1280, height: 800 },
    deviceScaleFactor: 1,
    locale: "zh-CN",
  });
  const page = await context.newPage();
  page.setDefaultTimeout(45000);

  const cdp = await context.newCDPSession(page);
  let frameIndex = 0;
  const startedAt = Date.now();
  const timestamps = [];

  cdp.on("Page.screencastFrame", async ({ data, sessionId }) => {
    frameIndex += 1;
    const file = `frame_${String(frameIndex).padStart(5, "0")}.jpg`;
    writeFileSync(path.join(OUT, file), Buffer.from(data, "base64"));
    timestamps.push({ file, t: Date.now() - startedAt });
    try {
      await cdp.send("Page.screencastFrameAck", { sessionId });
    } catch {
      /* session may close while acking */
    }
  });
  await cdp.send("Page.startScreencast", {
    format: "jpeg",
    quality: 78,
    maxWidth: 1280,
    maxHeight: 800,
    everyNthFrame: 1,
  });

  const pause = (ms) => page.waitForTimeout(ms);
  const scroll = async (delta, steps = 4) => {
    for (let index = 0; index < steps; index += 1) {
      await page.mouse.wheel(0, delta);
      await pause(120);
    }
  };

  await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  await pause(1200);
  await page.getByLabel("邮箱").fill("admin@acme.test");
  await page.getByLabel("密码").fill("tally-demo-2026");
  await pause(700);
  await page.getByRole("button", { name: "登录" }).click();
  await page.waitForURL("**/analysis");
  await pause(1200);

  await page
    .getByLabel("对账问题")
    .fill("2026 年 10 月，财务确认收入比订单系统少 372,000，差异在哪里？");
  await pause(700);
  await page.getByRole("button", { name: /开始对账/ }).click();
  await page.waitForURL(/\/analysis\/run_/);
  await page.waitForFunction(() => document.body.innerText.includes("独立验证通过"), undefined, {
    timeout: 120000,
  });
  await pause(1800);

  await scroll(620, 5);
  await pause(900);
  await page.getByRole("button", { name: "查看报告" }).click();
  await page.locator(".report").waitFor({ state: "visible" });
  await pause(1600);
  await scroll(520, 4);
  await pause(1200);

  const evidenceButton = page.getByRole("button", { name: "查看 SQL" }).first();
  await evidenceButton.scrollIntoViewIfNeeded();
  await pause(500);
  await evidenceButton.click();
  await page.locator(".drawer").waitFor({ state: "visible" });
  await pause(1500);
  await page.getByRole("button", { name: "关闭证据" }).click();
  await pause(600);

  await page.getByRole("link", { name: "治理中心" }).click();
  await page.getByText("AST Guard 检查项").waitFor({ state: "visible" });
  await pause(900);
  await scroll(900, 6);
  await pause(1600);
  await page.getByRole("link", { name: "评测面板" }).click();
  await page.getByText("指标对照").waitFor({ state: "visible" });
  await pause(2200);

  await cdp.send("Page.stopScreencast").catch(() => undefined);
  await browser.close();
  writeFileSync(
    path.join(OUT, "timestamps.json"),
    JSON.stringify({ startedAt, frames: timestamps }, null, 2),
    "utf-8",
  );
  console.log(`captured ${frameIndex} frames in ${((Date.now() - startedAt) / 1000).toFixed(1)}s`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
