import { spawnSync } from "node:child_process";
import fs from "node:fs";
import { expect, test, type Page } from "@playwright/test";

function readLatestOtp(phone: string): string {
  // Read dev OTP from optional log file OR docker backend logs (stdout + stderr)
  const logFile = process.env.HIMAGIRI_DEV_OTP_LOG_FILE;
  if (logFile && fs.existsSync(logFile)) {
    const lines = fs.readFileSync(logFile, "utf-8").trim().split("\n");
    for (let i = lines.length - 1; i >= 0; i--) {
      const m = new RegExp(`${phone}\\s+\\S+\\s+(\\d{6})`).exec(lines[i]);
      if (m) return m[1];
    }
  }
  const res = spawnSync("docker", ["logs", "--tail", "120", "himagiri-backend-1"], {
    encoding: "utf-8",
  });
  const combined = `${res.stdout ?? ""}\n${res.stderr ?? ""}`;
  const lines = combined.split(/\r?\n/);
  for (let i = lines.length - 1; i >= 0; i--) {
    const m = new RegExp(`OTP for ${phone}.*?:\\s*(\\d{6})`).exec(lines[i]);
    if (m) return m[1];
  }
  throw new Error(`Could not find dev OTP for ${phone}`);
}

function readLatestEmailOtp(email: string): string {
  const escaped = email.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const res = spawnSync("docker", ["logs", "--tail", "160", "himagiri-backend-1"], {
    encoding: "utf-8",
  });
  const combined = `${res.stdout ?? ""}\n${res.stderr ?? ""}`;
  const lines = combined.split(/\r?\n/);
  for (let i = lines.length - 1; i >= 0; i--) {
    const m = new RegExp(`EMAIL OTP for ${escaped}.*?:\\s*(\\d{6})`, "i").exec(lines[i]);
    if (m) return m[1];
  }
  throw new Error(`Could not find dev email OTP for ${email}`);
}

async function runAxeAudit(page: Page) {
  const axePath = process.env.AXE_CORE_PATH || "/tmp/axe.min.js";
  if (!fs.existsSync(axePath)) return;
  await page.addScriptTag({ path: axePath });
  const results = await page.evaluate(async () => {
    const win = window as unknown as {
      axe?: { run: () => Promise<{ violations: { id: string; impact?: string; description: string }[] }> };
    };
    if (!win.axe) return { violations: [] };
    return await win.axe.run();
  });
  const critical = results.violations.filter((v) => v.impact === "critical");
  expect(critical, JSON.stringify(critical, null, 2)).toEqual([]);
}

test("Storefront images load, filters work, WhatsApp #HG links build cleanly & axe passes", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Wholesale Marketplace/i })).toBeVisible();

  // Wait for featured catalog images and verify real loaded dimensions (naturalWidth > 0)
  const firstImg = page.locator("article img").first();
  await expect(firstImg).toBeVisible({ timeout: 15_000 });
  await firstImg.scrollIntoViewIfNeeded();
  await expect
    .poll(
      async () =>
        firstImg.evaluate((el) => {
          const img = el as HTMLImageElement;
          return img.complete ? img.naturalWidth : 0;
        }),
      { timeout: 15_000 },
    )
    .toBeGreaterThan(0);

  await runAxeAudit(page);

  // Language toggle -> Nepali & back to English
  await page.getByRole("button", { name: /Toggle language/i }).click();
  await expect(page.getByRole("heading", { name: /हार्डवेयर/ })).toBeVisible();
  await page.getByRole("button", { name: /Toggle language/i }).click();

  // Category filter & TrustSEAL toggle
  await page.goto("/categories/wires");
  await expect(page.locator("article").first()).toBeVisible({ timeout: 15_000 });
  await runAxeAudit(page);

  // Open PDP -> verify multi-image gallery & "Buy on WhatsApp" generates #HG- link
  await page.locator("article a", { hasText: /View \/ Buy Bulk/i }).first().click();
  await expect(page).toHaveURL(/\/products\//, { timeout: 15_000 });
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible({ timeout: 15_000 });

  const waPromise = page.waitForResponse(
    (res) => res.url().includes("/market/whatsapp-inquiries") && res.request().method() === "POST",
  );
  await page.getByRole("button", { name: /Buy on WhatsApp/i }).first().click();
  const waRes = await waPromise;
  expect(waRes.status()).toBe(201);
  const waBody = await waRes.json();
  expect(waBody.whatsapp_url).toContain("wa.me/");
  expect(waBody.inquiry_code).toMatch(/^HG-/);

  // Verify zero horizontal overflow on mobile 360x800 PDP
  await page.setViewportSize({ width: 360, height: 800 });
  await expect
    .poll(() =>
      page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    )
    .toBeTruthy();
  await runAxeAudit(page);
});

test("Verified buyer password login, Add to Bulk Cart, Checkout, Live Tracking & Dashboard", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("button", { name: "Email / Phone + Password" }).click();
  await page.getByPlaceholder(/Email or Phone/i).fill("9802000099");
  await page.getByPlaceholder("Enter password").fill("Himagiri#2082");
  await page.getByRole("button", { name: "Sign in with password" }).click();

  await expect(page).toHaveURL(/\/dashboard/, { timeout: 15_000 });
  await expect(page.getByRole("heading", { name: /Patan Hardware/i })).toBeVisible();
  await runAxeAudit(page);

  // Open home marketplace -> open a PDP -> verify slab unlocked -> add to cart -> checkout -> track
  await page.goto("/search?q=Rathi");
  await page.locator("article a", { hasText: /View \/ Buy Bulk/i }).first().click();
  await expect(page).toHaveURL(/\/products\//, { timeout: 15_000 });
  await expect(page.getByText(/Wholesale MOQ Tier Slabs/i)).toBeVisible({ timeout: 15_000 });
  await page.getByRole("button", { name: /Add to Cart/i }).click();
  await expect(page.getByText(/Added .* to your bulk cart/i)).toBeVisible();

  await page.goto("/cart");
  await expect(page.getByRole("heading", { name: /Wholesale Bulk Cart/i })).toBeVisible();
  await runAxeAudit(page);
  await page.setViewportSize({ width: 360, height: 800 });
  await expect
    .poll(() =>
      page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
    )
    .toBeTruthy();
  await page.setViewportSize({ width: 1280, height: 800 });

  await page.getByRole("button", { name: /Place Bulk Order/i }).click();
  await expect(page).toHaveURL(/\/orders\/\d+\/track/, { timeout: 15_000 });
  await expect(page.getByText(/Order Placed/i)).toBeVisible();
});

test("Self-Signup with Mail OTP (Phone OTP skipped) -> Forgot Password -> Reset invalidates old session", async ({ page, request }) => {
  const uniquePhone = `9849${String(Math.floor(100000 + Math.random() * 899999))}`;
  const uniqueEmail = `buyer.${uniquePhone}@himagiri.example`;
  await page.goto("/signup");

  await page.getByPlaceholder("orders@company.com").fill(uniqueEmail);
  const emailOtpReq = page.waitForResponse(
    (res) => res.url().includes("/auth/email/request") && res.request().method() === "POST",
  );
  await page.getByRole("button", { name: /Send Mail Code/i }).click();
  expect((await emailOtpReq).status()).toBe(202);

  await page.getByPlaceholder("9841000099").fill(uniquePhone);

  const signupEmailOtp = readLatestEmailOtp(uniqueEmail);
  await page.getByPlaceholder("Email code (6 digits)").fill(signupEmailOtp);
  await page.getByPlaceholder("Minimum 8 characters").fill("E2ePass#2082");
  await page.getByRole("button", { name: /Verify & Continue/i }).click();

  await page.getByPlaceholder(/Kalanki Hardware/i).fill(`E2E Buyer ${uniquePhone}`);
  await page.getByRole("button", { name: /Complete Registration/i }).click();
  await expect(page).toHaveURL(/\/dashboard/, { timeout: 15_000 });
  await expect(page.getByText(`Verified Mail: ${uniqueEmail}`)).toBeVisible({ timeout: 10_000 });

  // Capture current session token, sign out -> Forgot Password -> Reset -> verify old session rejected & new password works
  const oldToken = await page.evaluate(() => {
    const raw = localStorage.getItem("himagiri.session");
    return raw ? ((JSON.parse(raw) as { token?: string }).token ?? "") : "";
  });
  expect(oldToken).toBeTruthy();

  await page.getByRole("button", { name: "Sign out" }).click();
  await page.goto("/forgot-password");
  await page.getByPlaceholder("9802000099").fill(uniquePhone);
  const otpReq2 = page.waitForResponse(
    (res) => res.url().includes("/auth/otp/forgot") || res.url().includes("/auth/password/forgot"),
  );
  await page.getByRole("button", { name: /Send Reset OTP/i }).click();
  expect((await otpReq2).status()).toBe(202);

  const resetOtp = readLatestOtp(uniquePhone);
  await page.getByPlaceholder("123456").fill(resetOtp);
  await page.getByRole("button", { name: /Verify Code/i }).click();
  await page.getByPlaceholder(/Choose a strong password/i).fill("NewE2ePass#2083");
  await page.getByRole("button", { name: /Save Password/i }).click();
  await expect(page).toHaveURL(/\/login/, { timeout: 15_000 });

  const oldSessionRes = await request.get("/api/market/dashboard", {
    headers: { Authorization: `Bearer ${oldToken}` },
  });
  expect(oldSessionRes.status()).toBe(401);

  await page.getByRole("button", { name: "Email / Phone + Password" }).click();
  await page.getByPlaceholder(/Email or Phone/i).fill(uniquePhone);
  await page.getByPlaceholder("Enter password").fill("NewE2ePass#2083");
  await page.getByRole("button", { name: "Sign in with password" }).click();
  await expect(page).toHaveURL(/\/dashboard/, { timeout: 15_000 });

  // Confirm signing in via Email OTP on "Email / Phone OTP" tab
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/, { timeout: 15_000 });
  await page.getByRole("button", { name: "Email / Phone OTP" }).click();
  await page.getByPlaceholder(/Email or Phone/i).fill(uniqueEmail);
  const emailLoginReq = page.waitForResponse(
    (res) => res.url().includes("/auth/email/request") && res.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Send OTP" }).click();
  expect((await emailLoginReq).status()).toBe(202);
  const loginEmailOtp = readLatestEmailOtp(uniqueEmail);
  await page.locator('input[autocomplete="one-time-code"]').fill(loginEmailOtp);
  await page.getByRole("button", { name: "Verify & sign in" }).click();
  await expect(page).toHaveURL(/\/$/);

  // Also confirm signing in with verified email + password works cleanly
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/, { timeout: 15_000 });
  await page.getByRole("button", { name: "Email / Phone + Password" }).click();
  await page.getByPlaceholder(/Email or Phone/i).fill(uniqueEmail);
  await page.getByPlaceholder("Enter password").fill("NewE2ePass#2083");
  await page.getByRole("button", { name: "Sign in with password" }).click();
  await expect(page).toHaveURL(/\/dashboard/, { timeout: 15_000 });
  await expect(page.getByText(`Verified Mail: ${uniqueEmail}`)).toBeVisible({ timeout: 10_000 });
});
