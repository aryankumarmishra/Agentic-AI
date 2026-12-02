import { chromium } from "@playwright/test";
import { fileURLToPath } from "node:url";

const workspace = process.env.E2E_BASE_URL || "http://localhost:3000";
const snaps = fileURLToPath(new URL("../../docs/screenshots/", import.meta.url));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" });
  await page.goto(workspace);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: snaps + "landing.png", animations: "disabled" });
  await page.goto(workspace + "/workspace?demo=1");
  await page.getByRole("button", { name: "Start demo session" }).click();
  await page.getByRole("heading", { name: "What would you like to accomplish?" }).waitFor();
  await page.getByRole("textbox", { name: "Objective" }).fill("Calculate (12 + 8) * 6");
  await page.getByRole("button", { name: "Run objective" }).click();
  await page.locator(".assistant-output").waitFor({ timeout: 180000 });
  await page.screenshot({ path: snaps + "command.png", animations: "disabled" });
  await page.getByRole("button", { name: "Open workflow graph" }).click();
  await page.locator(".react-flow__node").first().waitFor();
  await page.screenshot({ path: snaps + "workflow.png", animations: "disabled" });
} finally {
  await browser.close();
}
