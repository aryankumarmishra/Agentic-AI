import { defineConfig, devices } from "@playwright/test";

const external = process.env.E2E_BASE_URL;

export default defineConfig({
  testDir: "./tests",
  testMatch: /.*\.spec\.ts/,
  timeout: 45_000,
  expect: { timeout: 14_000 },
  workers: 1,
  use: {
    baseURL: external || "http://localhost:3000",
    trace: "retain-on-failure",
    launchOptions: process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {},
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: external ? undefined : [
    {
      command: 'cd ../backend && DATABASE_URL=sqlite:///./playwright.db CHECKPOINT_PATH=./playwright-checkpoints.db DEMO_MODE=true LLM_PROVIDER=tools python -m uvicorn main:app --port 8010',
      url: "http://127.0.0.1:8010/ready", reuseExistingServer: !process.env.CI,
    },
    { command: "npm run start -- --port 3000", url: "http://localhost:3000", reuseExistingServer: !process.env.CI },
  ],
});
