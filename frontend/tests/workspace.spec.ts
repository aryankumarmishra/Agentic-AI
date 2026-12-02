import { expect, test, type Page } from "@playwright/test";

async function demo(page: Page) {
  await page.goto("/workspace?demo=1");
  await page.getByRole("button", { name: "Start demo session" }).click();
  await expect(page.getByRole("heading", { name: "What would you like to accomplish?" })).toBeVisible();
}

test("landing and mobile design reach the live workspace", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Beyond conversation. Built for action." })).toBeVisible();
  const hasOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(hasOverflow).toBe(false);
  await page.getByRole("link", { name: "Get started" }).click();
  await expect(page.getByRole("heading", { name: "Enter the command centre" })).toBeVisible();
  await page.getByRole("button", { name: "Toggle navigation" }).click();
  await expect(page.getByRole("navigation", { name: "Workspace navigation" })).toBeVisible();
});

test("calculator streams actual results and exposes the workflow graph", async ({ page }) => {
  await demo(page);
  await page.getByRole("textbox", { name: "Objective", exact: true }).fill("Calculate 13 * 7");
  await page.getByRole("button", { name: "Run objective" }).click();
  await expect(page.locator(".assistant-output")).toContainText("13 * 7 = 91");
  await expect(page.locator(".timeline")).toContainText("Task finished");
  await page.getByRole("button", { name: "Open workflow graph" }).click();
  await expect(page.locator(".react-flow__node").getByText("Evaluate expression")).toBeVisible();
});

test("changed approval arguments are reviewed before a simulated action", async ({ page }) => {
  await demo(page);
  await page.getByRole("button", { name: "Tools", exact: true }).click();
  await page.getByLabel("Action").selectOption("simulate_approval");
  await page.getByLabel("title", { exact: true }).fill("Initial approval title");
  await page.getByRole("button", { name: "Create approval request" }).click();
  await expect(page.getByText("Simulation · no external action")).toBeVisible();
  await page.getByRole("button", { name: "Edit request" }).click();
  await page.getByLabel("Exact arguments").fill(JSON.stringify({ title: "Edited approval title" }));
  await page.getByRole("button", { name: "Save and review" }).click();
  await expect(page.locator(".approval-card pre")).toContainText("Edited approval title");
  await page.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(page.locator(".assistant-output")).toContainText("Simulation approved: Edited approval title");
});

test("knowledge upload, search and preview reference actual indexed text", async ({ page }) => {
  await demo(page);
  await page.getByRole("button", { name: "Knowledge Base", exact: true }).click();
  await page.getByLabel("Upload documents").setInputFiles({
    name: "browser-source.md", mimeType: "text/markdown",
    buffer: Buffer.from("# Observations\nSeven solar collectors supplied 56 kWh."),
  });
  await expect(page.getByLabel("Select browser-source.md")).toBeEnabled();
  await page.getByRole("button", { name: "browser-source.md", exact: true }).click();
  await expect(page.getByRole("heading", { name: "browser-source.md" })).toBeVisible();
  await page.getByLabel("Search indexed passages").fill("solar collectors");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.locator("summary").filter({ hasText: "Observations" })).toHaveCount(2);
});

test("memory persists across workspace navigation and exports as JSON", async ({ page }) => {
  await demo(page);
  await page.getByRole("button", { name: "Memory Centre", exact: true }).click();
  await page.getByLabel("Content").fill("Provide a concise summary of test outcomes.");
  await page.getByRole("button", { name: "Save memory" }).click();
  await expect(page.getByText("Provide a concise summary of test outcomes.", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Task Manager", exact: true }).click();
  await page.getByRole("button", { name: "Memory Centre", exact: true }).click();
  await expect(page.getByText("Provide a concise summary of test outcomes.", { exact: true })).toBeVisible();
  const response = await page.request.get("/api/memory/export");
  expect(response.ok()).toBe(true);
  const contents = await response.json();
  expect(contents.some((entry: { content: string }) => entry.content.includes("test outcomes"))).toBe(true);
});
