import { spawnSync } from "node:child_process";
import { expect, test, type Page } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";

const API_URL = process.env.E2E_API_URL ?? "http://localhost:8000";
const OTP_LOG =
  process.env.E2E_OTP_LOG ??
  path.resolve(__dirname, "../../backend/var/dev_otp.log");

/**
 * The backend's dev OTP log file (double-gated: HIMAGIRI_ENV=dev AND
 * HIMAGIRI_DEV_LOG_OTP=true + HIMAGIRI_DEV_OTP_LOG_FILE). The code is never
 * returned over HTTP; reading the file (or dev Docker stdout) keeps production auth untouched.
 */
function latestOtp(phone: string): string {
  if (existsSync(OTP_LOG)) {
    const lines = readFileSync(OTP_LOG, "utf8")
      .split("\n")
      .filter((line) => line.includes(` ${phone} `));
    const last = lines.at(-1);
    const code = last?.trim().split(/\s+/).at(-1);
    if (code && /^\d{6}$/.test(code)) {
      return code;
    }
  }
  const res = spawnSync("docker", ["logs", "--tail", "80", "himagiri-backend-1"], {
    encoding: "utf-8",
  });
  const combined = `${res.stdout ?? ""}\n${res.stderr ?? ""}`;
  const dockerLines = combined.split(/\r?\n/);
  for (let i = dockerLines.length - 1; i >= 0; i--) {
    const m = new RegExp(`OTP for ${phone}.*?:\\s*(\\d{6})`).exec(dockerLines[i]);
    if (m) return m[1];
  }
  throw new Error(`no 6-digit OTP logged for ${phone} in ${OTP_LOG} or docker logs`);
}

async function login(page: Page, phone: string, code?: string): Promise<void> {
  await page.goto("/login");
  await page.getByPlaceholder("9800000002").fill(phone);
  const otpWait = code
    ? null
    : page.waitForResponse(
        (res) => res.url().includes("/auth/otp/request") && res.request().method() === "POST",
      );
  await page.getByRole("button", { name: "Send OTP" }).click();
  if (otpWait) await otpWait;
  const codeInput = page.locator('input[autocomplete="one-time-code"]');
  await expect(codeInput).toBeVisible();
  await codeInput.fill(code ?? latestOtp(phone));
  await page.getByRole("button", { name: "Verify & sign in" }).click();
}

/** Console errors + uncaught page errors, asserted at the end of a flow. */
function collectPageErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") errors.push(`console: ${msg.text()}`);
  });
  page.on("pageerror", (err) => errors.push(`pageerror: ${err.message}`));
  return errors;
}

async function sessionToken(page: Page): Promise<string> {
  const token = await page.evaluate(() => {
    const raw = localStorage.getItem("himagiri.session");
    const parsed = raw ? (JSON.parse(raw) as { token?: string }) : {};
    return parsed.token ?? "";
  });
  expect(token).toBeTruthy();
  return token;
}

test("Flow A — anchor supplier console", async ({ page, request }) => {
  const errors = collectPageErrors(page);

  await login(page, "9801000001");
  await expect(page).toHaveURL(/\/$/);
  await expect(
    page.getByRole("heading", { name: "Himalayan Hardware & Electricals" }),
  ).toBeVisible();
  expect(errors, errors.join("\n")).toEqual([]);

  // catalogue: 10 seeded hardware SKUs, every price NPR-formatted
  await page.goto("/catalogue");
  const productRows = page.locator("table tbody tr");
  await expect(productRows).toHaveCount(10);
  for (const row of await productRows.allTextContents()) {
    expect(row).toMatch(/NPR [\d,]+\.\d{2}/);
  }

  // orders: both confirmed totals render
  await page.goto("/orders");
  await expect(page.getByText("NPR 50,400.00", { exact: true })).toBeVisible();
  await expect(page.getByText("NPR 85,200.00", { exact: true })).toBeVisible();

  // loads: the seeded load plus the three seal-gate stamps
  await page.goto("/loads");
  const load = page.locator("article").filter({ hasText: "BA 2 KHA 4321" }).first();
  await expect(load).toBeVisible();
  const stamps = (await load.locator(".stamp").allTextContents()).join(" | ");
  expect(stamps).toMatch(/insurance/i);
  expect(stamps).toMatch(/VCTS/i);
  expect(stamps).toMatch(/freight/i);

  // udharo: aging rows render and the Tally/BUSY export answers 200
  await page.goto("/udharo");
  const aging = page.locator("section").filter({ hasText: "Aging buckets" });
  await expect(aging.locator("tbody tr").first()).toBeVisible();
  const token = await sessionToken(page);
  const exportRes = await request.get(`${API_URL}/ledger/export`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(exportRes.status()).toBe(200);
  expect(exportRes.headers()["content-type"]).toContain("text/csv");
});

test("Flow B — wholesaler tier catalogue + private site ledger", async ({ page }) => {
  await login(page, "9802000001");
  await expect(page).toHaveURL(/\/$/);

  await page.goto("/catalogue");
  await page.locator("main").getByRole("combobox").selectOption({ index: 1 });
  const rows = page.locator("table tbody tr");
  await expect(rows).toHaveCount(10);
  // Gold tier price visible, Standard tier price must never leak to this dealer
  await expect(page.getByText("NPR 4,850.00", { exact: true })).toBeVisible();
  await expect(page.getByText("NPR 5,150.00", { exact: true })).toHaveCount(0);

  await page.goto("/udharo");
  await expect(page.getByText("Kumar Construction — Bhaisepati")).toBeVisible();
  await expect(page.getByText("NPR 1,350.00", { exact: true })).toBeVisible();
});

test("Flow C — platform admin dashboard", async ({ page }) => {
  const errors = collectPageErrors(page);

  await login(page, "9800000001");
  await expect(page.getByRole("heading", { name: "Admin" })).toBeVisible();
  await expect(page.locator(".note-error")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Sign in" })).toHaveCount(0);
  expect(errors, errors.join("\n")).toEqual([]);
});

test("Flow D — unregistered phone is rejected", async ({ page }) => {
  await page.goto("/login");
  await page.getByPlaceholder("9800000002").fill("9807808150");
  await page.getByRole("button", { name: "Send OTP" }).click();
  await page.locator('input[autocomplete="one-time-code"]').fill("123456");
  await page.getByRole("button", { name: "Verify & sign in" }).click();
  await expect(page.getByText("invalid phone or code")).toBeVisible();
});
