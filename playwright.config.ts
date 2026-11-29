import { defineConfig, devices } from "@playwright/test";

const python = process.env.VALORO_TEST_PYTHON ?? ".venv/bin/python";

export default defineConfig({
  testDir: "./tests/browser",
  workers: 1,
  use: { baseURL: "http://127.0.0.1:3000", trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], channel: process.env.VALORO_CHROME_CHANNEL } },
    { name: "mobile", use: { ...devices["Pixel 7"], channel: process.env.VALORO_CHROME_CHANNEL } },
  ],
  webServer: [
    {
      command: `PYTHONPATH=backend ${python} tests/browser/gateway.py runserver 127.0.0.1:8000 --noreload`,
      url: "http://127.0.0.1:8000/api/v1/health/ready/",
      reuseExistingServer: false,
    },
    {
      command: "npm run dev",
      url: "http://127.0.0.1:3000",
      reuseExistingServer: false,
    },
  ],
});
