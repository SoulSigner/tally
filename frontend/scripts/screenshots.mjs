/**
 * Capture real screenshots of the running console for README / portfolio.
 *
 * Usage (from frontend/):
 *   node scripts/screenshots.mjs
 *
 * Requires the API + worker on http://127.0.0.1:8000 and playwright-core
 * (installed with --no-save). Uses the locally installed Chrome binary.
 */
import { appendFileSync, mkdirSync } from "node:fs";
import path from "node:path";

import { chromium } from "playwright-core";

const BASE = process.env.TALLY_BASE ?? "http://127.0.0.1:8000";
const CHROME =
  process.env.CHROME_PATH ?? "C:/Program Files/Google/Chrome/Application/chrome.exe";
const OUT = path.resolve(process.cwd(), "..", "docs", "screenshots");
mkdirSync(OUT, { recursive: true });
const LOG = path.join(OUT, "progress.log");

function log(message) {
  appendFileSync(LOG, `${new Date().toISOString()} ${message}\n`);
}

let browser;
let page;

async function step(name, action) {
  log(`start ${name}`);
  try {
    await action();
    log(`done ${name}`);
  } catch (error) {
    log(`FAIL ${name}: ${error.message}`);
    try {
      await page.screenshot({ path: path.join(OUT, `fail-${name}.png`), fullPage: false });
    } catch {
      /* ignore */
    }
    throw error;
  }
}

async function main() {
  log("launching chrome");
  browser = await chromium.launch({
    executablePath: CHROME,
    headless: true,
    args: ["--no-sandbox", "--disable-dev-shm-usage"],
  });
  page = await browser.newPage({
    viewport: { width: 1440, height: 960 },
    deviceScaleFactor: 1,
    locale: "zh-CN",
  });
  page.setDefaultTimeout(45000);

  await step("login-page", async () => {
    await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
    await page.getByText("收入对账与指标口径治理 Agent").waitFor();
    await page.screenshot({ path: path.join(OUT, "01-login.png"), fullPage: true });
  });

  await step("login-submit", async () => {
    await page.getByLabel("邮箱").fill("admin@acme.test");
    await page.getByLabel("密码").fill("tally-demo-2026");
    await page.getByRole("button", { name: "登录" }).click();
    await page.waitForURL("**/analysis", { timeout: 30000 });
    await page.waitForSelector("textarea[name='question']");
    await page.addStyleTag({
      content: ".topbar{position:static !important;} .drawer{position:absolute !important;}",
    });
    await page.evaluate(() => {
      document.querySelectorAll(".topbar").forEach((element) => {
        element.style.position = "static";
        element.style.top = "auto";
      });
    });
    await page.screenshot({ path: path.join(OUT, "02-analysis-empty.png"), fullPage: true });
  });

  await step("run-analysis", async () => {
    await page
      .getByLabel("对账问题")
      .fill("2026 年 10 月，财务确认收入比订单系统少 372,000，差异在哪里？");
    await page.getByRole("button", { name: /开始对账/ }).click();
    await page.waitForURL(/\/analysis\/run_/, { timeout: 30000 });
    await page.waitForFunction(
      () => document.body.innerText.includes("独立验证通过"),
      undefined,
      { timeout: 120000 },
    );
    await page.waitForTimeout(800);
    await page.screenshot({ path: path.join(OUT, "03-analysis.png"), fullPage: true });
  });

  await step("report", async () => {
    await page.getByRole("button", { name: "查看报告" }).click();
    await page.locator(".report").waitFor({ state: "visible" });
    await page.screenshot({ path: path.join(OUT, "04-report.png"), fullPage: true });
  });

  await step("evidence", async () => {
    await page.getByRole("button", { name: "查看 SQL" }).first().click();
    await page.locator(".drawer").waitFor({ state: "visible" });
    await page.waitForTimeout(500);
    await page.screenshot({ path: path.join(OUT, "05-evidence.png"), fullPage: false });
  });

  await step("governance", async () => {
    await page.getByRole("button", { name: "关闭证据" }).click();
    await page.getByRole("link", { name: "治理中心" }).click();
    await page.getByText("AST Guard 检查项").waitFor({ state: "visible" });
    await page.waitForTimeout(600);
    await page.screenshot({ path: path.join(OUT, "06-governance.png"), fullPage: true });
  });

  await step("evaluation", async () => {
    await page.getByRole("link", { name: "评测面板" }).click();
    await page.getByText("评测结果尚未生成").waitFor({ state: "visible" });
    await page.screenshot({ path: path.join(OUT, "07-evaluation.png"), fullPage: true });
  });
}

main()
  .then(() => log("all screenshots captured"))
  .catch((error) => {
    log(`ERROR ${error.message}`);
    process.exitCode = 1;
  })
  .finally(async () => {
    if (browser) {
      await browser.close().catch(() => undefined);
    }
    log("browser closed");
    process.exit(process.exitCode ?? 0);
  });
