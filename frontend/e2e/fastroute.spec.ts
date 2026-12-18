import { expect, test } from "@playwright/test";

test.describe("Fast Route End-to-End Suite", () => {
  test("verifies clean UI without pills/banner, pop-out route details, free-text places, and multimodal routes", async ({
    page,
  }) => {
    test.setTimeout(60000);
    const errors: string[] = [];
    page.on("pageerror", (err) => errors.push(err.message));

    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/");

    // Pure typographic header (no logo) and removed clutter controls
    const header = page.locator("header");
    await expect(header.getByText("Fast", { exact: true })).toBeVisible();
    await expect(header.getByText("Route", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Mahalakshmi", exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Luggage", exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Night Safe", exact: true })).toHaveCount(0);
    await expect(page.getByText(/Live road flow|live traffic delay/)).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Simulate" })).toHaveCount(0);

    // Wait for initial route calculation
    await expect(page.getByText("Quickest")).toBeVisible({ timeout: 12000 });
    await expect(page.getByText("/min saved")).toHaveCount(0);

    // Clicking a route opens Pop-Out Modal
    await page.getByRole("button", { name: /Alwal Direct Lateral/ }).click();
    const dialog = page.getByRole("dialog", { name: /Alwal Direct Lateral/ });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByText("Route Hops (tap hop to zoom map)")).toBeVisible();

    await dialog.getByRole("button", { name: /Alwal.*Gandimaisamma/ }).click();
    await dialog.getByRole("button", { name: "All 3 Modes" }).click();

    await expect(page.getByRole("heading", { name: "Ride Categories" })).toBeVisible();
    await expect(page.getByText("Bike Taxi", { exact: true })).toBeVisible();
    await expect(page.getByText("Auto Rickshaw", { exact: true })).toBeVisible();
    await expect(page.getByText("Economy Cab", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Close RideCheap drawer" }).click();

    await expect(page.getByRole("button", { name: "Reset View" })).toBeVisible();
    await page.getByRole("button", { name: "Reset View" }).click();

    // Start & Pause Navigation
    await page.getByRole("button", { name: "Start Navigation" }).click();
    await expect(page.getByRole("button", { name: "Pause Navigation" })).toBeVisible();
    await page.getByRole("button", { name: "Pause Navigation" }).click();

    // Test free-text random place search (Hitech City -> Charminar -> Deshnok)
    const fromInput = page.locator("#from-input");
    await fromInput.click();
    await fromInput.fill("Hitech City Hyderabad");
    await expect(page.getByRole("button", { name: /Hitech City/i }).first()).toBeVisible({
      timeout: 10000,
    });
    await page.getByRole("button", { name: /Hitech City/i }).first().click();

    const toInput = page.locator("#to-input");
    await toInput.click();
    await toInput.fill("Charminar Hyderabad");
    await expect(page.getByRole("button", { name: /Charminar/i }).first()).toBeVisible({
      timeout: 10000,
    });
    const customResp = page.waitForResponse(
      (res) =>
        res.url().includes("/api/optimize") &&
        res.status() === 200 &&
        (res.request().postData()?.includes("Charminar") ?? false),
    );
    await page.getByRole("button", { name: /Charminar/i }).first().click();
    await customResp;

    await expect(page.getByRole("button", { name: /Direct Rapido Bike/ })).toBeVisible({
      timeout: 10000,
    });
    await expect(page.getByRole("button", { name: /Hyderabad Metro/ })).toBeVisible();

    await toInput.click();
    await toInput.fill("Deshnok Rajasthan");
    await expect(page.getByRole("button", { name: /Deshnok/i }).first()).toBeVisible({
      timeout: 10000,
    });
    const deshnokResp = page.waitForResponse(
      (res) =>
        res.url().includes("/api/optimize") &&
        res.status() === 200 &&
        (res.request().postData()?.includes("Deshnok") ?? false),
    );
    await page.getByRole("button", { name: /Deshnok/i }).first().click();
    await deshnokResp;

    await expect(page.getByRole("button", { name: /Flight \(HYD/ })).toBeVisible({
      timeout: 10000,
    });
    await expect(page.getByRole("button", { name: /Express Train/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Car \/ Cab Drive/ })).toBeVisible();
    await expect(page.getByText("₹425–₹450")).toHaveCount(0);

    expect(errors).toEqual([]);
  });

  test("maintains accurate distance after urban search and supports Telangana & all-India corridors", async ({
    page,
  }) => {
    test.setTimeout(60000);
    const errors: string[] = [];
    page.on("pageerror", (err) => errors.push(err.message));

    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/");
    await expect(page.getByText("Quickest")).toBeVisible({ timeout: 12000 });

    const fromInput = page.locator("#from-input");
    const toInput = page.locator("#to-input");

    // 1. Query an urban origin first (populates road leg cache near MYP/SC/MGBS)
    await fromInput.click();
    await fromInput.fill("Hitech City Hyderabad");
    await expect(page.getByRole("button", { name: /Hitech City/i }).first()).toBeVisible({
      timeout: 15000,
    });
    const urbanResp = page.waitForResponse(
      (res) =>
        res.url().includes("/api/optimize") &&
        res.status() === 200 &&
        (res.request().postData()?.includes("Hitech City") ?? false),
    );
    await page.getByRole("button", { name: /Hitech City/i }).first().click();
    await urbanResp;

    // 2. Switch to Bhadradri Kothagudem -> Gandimaisamma (~285 km) and verify zero 5.85 km / 38m bug
    await fromInput.click();
    await fromInput.fill("Kothagudem");
    await expect(page.getByRole("button", { name: /Kothagudem/i }).first()).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("button", { name: /Kothagudem/i }).first().click();

    await toInput.click();
    await toInput.fill("Gandimaisamma");
    await expect(page.getByRole("button", { name: /Gandimaisamma/i }).first()).toBeVisible({
      timeout: 10000,
    });
    const ktdResp = page.waitForResponse(
      (res) =>
        res.url().includes("/api/optimize") &&
        res.status() === 200 &&
        (res.request().postData()?.includes("Kothagudem") ?? false),
    );
    await page.getByRole("button", { name: /Gandimaisamma/i }).first().click();
    await ktdResp;

    await expect(page.getByRole("button", { name: /Via Secunderabad/ })).toBeVisible({
      timeout: 15000,
    });
    await expect(page.getByRole("button", { name: /Via MGBS \+ Hyderabad Metro/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Via Miyapur/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Express Train/ })).toBeVisible();

    await page.getByRole("button", { name: /Via Miyapur/ }).click();
    const mypDialog = page.getByRole("dialog", { name: /Via Miyapur/ });
    await expect(mypDialog).toBeVisible();
    await expect(mypDialog.getByText(/38–59 min|5\.85 km/)).toHaveCount(0);
    await expect(mypDialog.getByText(/\dh \d+m/)).toBeVisible();
    await mypDialog.getByRole("button", { name: "Back to List" }).click();

    expect(errors).toEqual([]);
  });

  test("shows all multimodal possibilities (Flight, Train, Bus) and Fastest/Cheapest for Pondicherry", async ({
    page,
  }) => {
    test.setTimeout(60000);
    const errors: string[] = [];
    page.on("pageerror", (err) => errors.push(err.message));

    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/");
    await expect(page.getByText("Quickest")).toBeVisible({ timeout: 12000 });

    const fromInput = page.locator("#from-input");
    const toInput = page.locator("#to-input");

    await fromInput.click();
    await fromInput.fill("Madhya Pradesh");
    await expect(page.getByRole("button", { name: /Madhya Pradesh.*Exact/i }).first()).toBeVisible({
      timeout: 15000,
    });
    await fromInput.press("Enter");

    await toInput.click();
    await toInput.fill("Pondicherry");
    await expect(page.getByRole("button", { name: /Puducherry/i }).first()).toBeVisible({
      timeout: 15000,
    });
    const pondyResp = page.waitForResponse(
      (res) =>
        res.url().includes("/api/optimize") &&
        res.status() === 200 &&
        (res.request().postData()?.includes("Puducherry") ?? false),
    );
    await toInput.press("Enter");
    await pondyResp;

    await expect(page.getByText(/Fastest:/)).toBeVisible({ timeout: 15000 });
    await expect(page.getByText(/Cheapest:/)).toBeVisible();
    await expect(page.getByRole("button", { name: /Flight \(.*PNY/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Flight \+ Express \(.*MAA/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Express Train \(.*PDY/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Train \+ Bus via/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Via Kilambakkam KCBT/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Car \/ Cab Drive/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Interstate Bus \(Road Route/ })).toHaveCount(0);

    // Verify Jalgaon -> Gandimaisamma omits fake Interstate Bus / Miyapur and ranks Flight Fastest + Train Cheapest
    await fromInput.click();
    await fromInput.fill("Jalgaon");
    await expect(page.getByRole("button", { name: /Jalgaon.*Exact/i }).first()).toBeVisible({
      timeout: 15000,
    });
    await fromInput.press("Enter");

    await toInput.click();
    await toInput.fill("Gandimaisamma");
    await expect(page.getByRole("button", { name: /Gandimaisamma/i }).first()).toBeVisible({
      timeout: 10000,
    });
    const jlgResp = page.waitForResponse(
      (res) =>
        res.url().includes("/api/optimize") &&
        res.status() === 200 &&
        (res.request().postData()?.includes("Jalgaon") ?? false),
    );
    await toInput.press("Enter");
    await jlgResp;

    await expect(page.getByRole("button", { name: /Flight \(JLG/ })).toBeVisible({ timeout: 15000 });
    await expect(page.getByRole("button", { name: /Express Train \(JL/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Via Secunderabad/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Car \/ Cab Drive/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Interstate Bus \(Road Route/ })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Via Miyapur/ })).toHaveCount(0);

    expect(errors).toEqual([]);
  });

  test("finds nearest stop from device GPS geolocation and opens route pop-out on mobile", async ({
    browser,
  }) => {
    const context = await browser.newContext({
      viewport: { width: 390, height: 844 },
      geolocation: { latitude: 17.502, longitude: 78.505 },
      permissions: ["geolocation"],
    });
    const page = await context.newPage();
    await page.goto("/");

    await page.getByRole("button", { name: /Near Me/ }).click();
    await expect(page.getByText(/Nearest: Alwal/)).toBeVisible();
    await expect(page.locator("#from-input")).toHaveValue(/Alwal/);

    await page.getByRole("button", { name: /Direct/ }).first().click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    await dialog.getByRole("button", { name: "Start Navigation" }).click();
    await expect(dialog).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Pause Navigation" })).toBeVisible();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(overflow).toBe(false);
    await context.close();
  });
});
