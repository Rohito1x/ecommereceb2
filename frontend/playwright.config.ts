import { defineConfig } from "@playwright/test";

/**
 * E2E runs against the local stack started by hand:
 *   backend  : HIMAGIRI_ENV=dev HIMAGIRI_DEV_LOG_OTP=true \
 *              HIMAGIRI_DEV_OTP_LOG_FILE=var/dev_otp.log \
 *              uv run uvicorn app.main:app --port 8000
 *   frontend : npm run dev
 * Tests share one backend/database, so they run serially.
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    acceptDownloads: true,
  },
});
