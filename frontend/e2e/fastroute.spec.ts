import { expect, test } from "@playwright/test";

test.describe("Fast Route End-to-End Suite", () => {
  test("verifies clean UI without pills/banner, pop-out route details, free-text places, and multimodal routes", async ({
    page,
  }) => {
    test.setTimeout(90000);
    const errors: string[] = [];
    page.on("pageerror", (err) => errors.push(err.message));

    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/");

    // Pure typographic header (no logo) and empty default start (no hardcoded GDK -> GDM)
    const header = page.locator("header");
    await expect(header.getByText("Fast", { exact: true })).toBeVisible();
    await expect(header.getByText("Route", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Mahalakshmi", exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Luggage", exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Night Safe", exact: true })).toHaveCount(0);
    await expect(page.getByText(/Live road flow|live traffic delay/)).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Simulate" })).toHaveCount(0);
    await expect(page.locator("#from-input")).toHaveValue("");
    await expect(page.locator("#to-input")).toHaveValue("");
    await expect(page.getByText("Where are you heading?")).toBeVisible();

    // Select Godavarikhani Bus Stand -> Gandimaisamma X Roads explicitly
    const fromInput = page.locator("#from-input");
    const toInput = page.locator("#to-input");
    await fromInput.click();
    await fromInput.fill("Godavarikhani Bus Stand");
    await expect(page.getByRole("option", { name: /Godavarikhani Bus Stand/i }).first()).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("option", { name: /Godavarikhani Bus Stand/i }).first().click();

    await toInput.click();
    await toInput.fill("Gandimaisamma X Roads");
    await expect(page.getByRole("option", { name: /Gandimaisamma X Roads/i }).first()).toBeVisible({
      timeout: 15000,
    });
    const initResp = page.waitForResponse(
      (res) => res.url().includes("/api/optimize") && res.status() === 200,
    );
    await page.getByRole("option", { name: /Gandimaisamma X Roads/i }).first().click();
    await initResp;

    await expect(page.getByText("Quickest")).toBeVisible({ timeout: 20000 });
    await expect(page.getByText("/min saved")).toHaveCount(0);

    // Pop-up departure calendar opens with Date (min=today), Time textbox, and AM/PM toggle
    await page.getByRole("button", { name: "Choose departure time" }).click();
    const departDialog = page.getByRole("dialog", { name: "Departure time" });
    await expect(departDialog.getByText("Plan Departure")).toBeVisible();
    const dateInput = departDialog.locator("#depart-date-input");
    await expect(dateInput).toHaveAttribute("min", /^\d{4}-\d{2}-\d{2}$/);
    const timeInput = departDialog.locator("#depart-time-input");
    await timeInput.fill("09:15");
    await departDialog.getByRole("group", { name: "AM or PM" }).getByRole("button", { name: "PM" }).click();
    const tomorrow = new Date(Date.now() + 86400000);
    const tomorrowIso = `${tomorrow.getFullYear()}-${String(tomorrow.getMonth() + 1).padStart(2, "0")}-${String(tomorrow.getDate()).padStart(2, "0")}`;
    await dateInput.fill(tomorrowIso);
    const departResp = page.waitForResponse(
      (res) =>
        res.url().includes("/api/optimize") &&
        res.status() === 200 &&
        (res.request().postData()?.includes(`${tomorrowIso}T21:15`) ?? false),
    );
    await departDialog.getByRole("button", { name: "Apply" }).click();
    await departResp;
    await expect(departDialog).toHaveCount(0);
    await page.getByRole("button", { name: "Choose departure time" }).click();
    const leaveNowResp = page.waitForResponse(
      (res) => res.url().includes("/api/optimize") && res.status() === 200,
    );
    await page.getByRole("dialog", { name: "Departure time" }).getByRole("button", { name: "Reset to Now" }).click();
    await leaveNowResp;
    await expect(page.getByRole("button", { name: /Usual Bus via Secunderabad/ })).toBeVisible();

    // Clicking a route opens Pop-Out Modal
    await page.getByRole("button", { name: /Alwal Direct Lateral/ }).click();
    const dialog = page.getByRole("dialog", { name: /Alwal Direct Lateral/ });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByText("Route Hops (tap hop to zoom map)")).toBeVisible();
    await expect(dialog.getByText("Boards:").first()).toBeVisible();
    await expect(dialog.getByText("Drops:").first()).toBeVisible();
    await expect(page.getByText(/CUSTOM_ORIGIN|CUSTOM_DEST/)).toHaveCount(0);
    await expect(dialog.getByText(/m wait/)).toHaveCount(0);
    await expect(dialog.getByText("Clear", { exact: true })).toHaveCount(0);

    await dialog.getByRole("button", { name: /Alwal.*Gandimaisamma/ }).click();
    await dialog.getByRole("button", { name: "All 3 Modes" }).click();

    await expect(page.getByRole("heading", { name: "Ride Categories" })).toBeVisible();
    await expect(page.getByText("Bike Taxi", { exact: true })).toBeVisible();
    await expect(page.getByText("Auto Rickshaw", { exact: true })).toBeVisible();
    await expect(page.getByText("Economy Cab", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Close ride categories drawer" }).click();

    await expect(page.getByRole("button", { name: "Reset View" })).toBeVisible();
    await page.getByRole("button", { name: "Reset View" }).click();

    // Start & Pause Navigation
    await page.getByRole("button", { name: "Start Navigation" }).click();
    await expect(page.getByRole("button", { name: "Pause Navigation" })).toBeVisible();
    await page.getByRole("button", { name: "Pause Navigation" }).click();

    // Test free-text random place search (Hitech City -> Charminar -> Deshnok)
    await fromInput.click();
    await fromInput.fill("Hitech City Hyderabad");
    await expect(
      page.getByRole("option", { name: /HITE?C\s*City|Hitech\s*City/i }).first(),
    ).toBeVisible({
      timeout: 10000,
    });
    await page.getByRole("option", { name: /HITE?C\s*City|Hitech\s*City/i }).first().click();

    await toInput.click();
    await toInput.fill("Charminar Hyderabad");
    await expect(page.getByRole("option", { name: /Charminar/i }).first()).toBeVisible({
      timeout: 10000,
    });
    const customResp = page.waitForResponse(
      (res) =>
        res.url().includes("/api/optimize") &&
        res.status() === 200 &&
        (res.request().postData()?.includes("Charminar") ?? false),
    );
    await page.getByRole("option", { name: /Charminar/i }).first().click();
    await customResp;

    await expect(page.getByRole("button", { name: /Direct Rapido Bike/ })).toBeVisible({
      timeout: 10000,
    });
    await expect(page.getByRole("button", { name: /Hyderabad Metro/ })).toBeVisible();

    await toInput.click();
    await toInput.fill("Deshnok Rajasthan");
    await expect(page.getByRole("option", { name: /Deshnok/i }).first()).toBeVisible({
      timeout: 10000,
    });
    const deshnokResp = page.waitForResponse(
      (res) =>
        res.url().includes("/api/optimize") &&
        res.status() === 200 &&
        (res.request().postData()?.includes("Deshnok") ?? false),
    );
    await page.getByRole("option", { name: /Deshnok/i }).first().click();
    await deshnokResp;

    await expect(page.getByRole("button", { name: /Express Train/ }).first()).toBeVisible({
      timeout: 10000,
    });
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

    const fromInput = page.locator("#from-input");
    const toInput = page.locator("#to-input");

    // 1. Query an urban corridor first (populates road leg cache near MYP/SC/MGBS)
    await fromInput.click();
    await fromInput.fill("Hitech City Hyderabad");
    await expect(
      page.getByRole("option", { name: /HITE?C\s*City|Hitech\s*City/i }).first(),
    ).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("option", { name: /HITE?C\s*City|Hitech\s*City/i }).first().click();

    await toInput.click();
    await toInput.fill("Gandimaisamma");
    await expect(page.getByRole("option", { name: /Gandimaisamma/i }).first()).toBeVisible({
      timeout: 15000,
    });
    const urbanResp = page.waitForResponse(
      (res) =>
        res.url().includes("/api/optimize") &&
        res.status() === 200 &&
        /HITEC|Hitech/i.test(res.request().postData() ?? ""),
    );
    await page.getByRole("option", { name: /Gandimaisamma/i }).first().click();
    await urbanResp;

    // 2. Switch to Bhadradri Kothagudem -> Gandimaisamma (~285 km) and verify zero 5.85 km / 38m bug
    await fromInput.click();
    await fromInput.fill("Kothagudem");
    await expect(page.getByRole("option", { name: /Kothagudem/i }).first()).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("option", { name: /Kothagudem/i }).first().click();

    await toInput.click();
    await toInput.fill("Gandimaisamma");
    await expect(page.getByRole("option", { name: /Gandimaisamma/i }).first()).toBeVisible({
      timeout: 10000,
    });
    const ktdResp = page.waitForResponse(
      (res) =>
        res.url().includes("/api/optimize") &&
        res.status() === 200 &&
        (res.request().postData()?.includes("Kothagudem") ?? false),
    );
    await page.getByRole("option", { name: /Gandimaisamma/i }).first().click();
    await ktdResp;

    await expect(page.getByRole("button", { name: /Via Secunderabad/ })).toBeVisible({
      timeout: 15000,
    });
    await expect(
      page.getByRole("button", { name: /Via (MGBS|MYP|SC\/JBS|UPL) \+ Hyderabad Metro/ }),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: /Via Miyapur/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Express Train/ }).first()).toBeVisible();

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

    const fromInput = page.locator("#from-input");
    const toInput = page.locator("#to-input");

    await fromInput.click();
    await fromInput.fill("Madhya Pradesh");
    await expect(page.getByRole("option", { name: /Madhya Pradesh.*Exact/i }).first()).toBeVisible({
      timeout: 15000,
    });
    await fromInput.press("Enter");

    await toInput.click();
    await toInput.fill("Pondicherry");
    await expect(page.getByRole("option", { name: /Puducherry/i }).first()).toBeVisible({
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
    await expect(page.getByRole("button", { name: /Express Train \(.*PDY/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Train \+ Bus via/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Via Kilambakkam KCBT/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Car \/ Cab Drive/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Interstate Bus \(Road Route/ })).toHaveCount(0);

    // Verify Jalgaon -> Gandimaisamma omits fake Interstate Bus / Miyapur and ranks Flight Fastest + Train Cheapest
    await fromInput.click();
    await fromInput.fill("Jalgaon");
    await expect(page.getByRole("option", { name: /Jalgaon.*Exact/i }).first()).toBeVisible({
      timeout: 15000,
    });
    await fromInput.press("Enter");

    await toInput.click();
    await toInput.fill("Gandimaisamma");
    await expect(page.getByRole("option", { name: /Gandimaisamma/i }).first()).toBeVisible({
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

    await expect(page.getByRole("button", { name: /Express Train \(JL/ }).first()).toBeVisible({
      timeout: 15000,
    });
    await expect(page.getByRole("button", { name: /Via Secunderabad/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Own Car \(Fuel \+ Tolls/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /BlaBlaCar Carpool/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Car \/ Cab Drive/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Alternate Highway/ })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Interstate Bus \(Road Route/ })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Via Miyapur/ })).toHaveCount(0);

    expect(errors).toEqual([]);
  });

  test("resolves live GPS via reverse geocode without overwriting To to Alwal on mobile", async ({
    browser,
  }) => {
    const context = await browser.newContext({
      viewport: { width: 390, height: 844 },
      geolocation: { latitude: 17.5476, longitude: 78.4041 },
      permissions: ["geolocation"],
    });
    const page = await context.newPage();
    await page.goto("/");

    await expect(page.locator("#from-input")).toHaveValue("");
    await expect(page.locator("#to-input")).toHaveValue("");

    const revResp = page.waitForResponse(
      (res) => res.url().includes("/api/places/reverse") && res.status() === 200,
    );
    await page.getByRole("button", { name: /Near Me/ }).click();
    await revResp;

    await expect(page.getByText(/Live location:/)).toBeVisible();
    await expect(page.locator("#from-input")).not.toHaveValue("");
    // Must NEVER overwrite destination to Alwal or Gandimaisamma
    await expect(page.locator("#to-input")).toHaveValue("");

    // Now pick a destination explicitly and verify mobile route cards + pop-out + footer pill bounds
    const toInput = page.locator("#to-input");
    await toInput.click();
    await toInput.fill("Charminar Hyderabad");
    await expect(page.getByRole("option", { name: /Charminar/i }).first()).toBeVisible({
      timeout: 15000,
    });
    const optResp = page.waitForResponse(
      (res) => res.url().includes("/api/optimize") && res.status() === 200,
    );
    await page.getByRole("option", { name: /Charminar/i }).first().click();
    await optResp;

    await expect(page.getByText("Quickest")).toBeVisible({ timeout: 20000 });
    await page.locator("aside button[aria-pressed]").filter({ hasText: /₹/ }).first().click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    await dialog.getByRole("button", { name: "Start Navigation" }).click();
    await expect(dialog).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Pause Navigation" })).toBeVisible();

    // Verify no horizontal overflow and drop-fare pill stays cleanly inside mobile viewport
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(overflow).toBe(false);
    const pillBox = await page.locator("footer button span").first().boundingBox();
    if (pillBox) {
      expect(pillBox.x).toBeGreaterThanOrEqual(0);
      expect(pillBox.x + pillBox.width).toBeLessThanOrEqual(390);
    }
    await context.close();
  });

  test("swapping From and To preserves realistic trunk fares and Fastest/Cheapest ranking", async ({
    page,
  }) => {
    test.setTimeout(45000);
    const errors: string[] = [];
    page.on("pageerror", (err) => errors.push(err.message));

    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/");

    const fromInput = page.locator("#from-input");
    const toInput = page.locator("#to-input");
    await fromInput.click();
    await fromInput.fill("Godavarikhani Bus Stand");
    await expect(page.getByRole("option", { name: /Godavarikhani Bus Stand/i }).first()).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("option", { name: /Godavarikhani Bus Stand/i }).first().click();

    await toInput.click();
    await toInput.fill("Gandimaisamma X Roads");
    await expect(page.getByRole("option", { name: /Gandimaisamma X Roads/i }).first()).toBeVisible({
      timeout: 15000,
    });
    const initResp = page.waitForResponse(
      (res) => res.url().includes("/api/optimize") && res.status() === 200,
    );
    await page.getByRole("option", { name: /Gandimaisamma X Roads/i }).first().click();
    await initResp;
    await expect(page.getByText("Quickest")).toBeVisible({ timeout: 20000 });

    const swapBtn = page.getByRole("button", { name: "Swap From and To" });
    const swapResp = page.waitForResponse(
      (res) => res.url().includes("/api/optimize") && res.status() === 200,
    );
    await swapBtn.click();
    await swapResp;

    await expect(page.locator("#from-input")).toHaveValue(/Gandimaisamma/);
    await expect(page.locator("#to-input")).toHaveValue(/Godavarikhani/);
    await expect(page.getByText("Quickest")).toBeVisible();
    await expect(page.getByRole("button", { name: /Direct via Alwal & Shamirpet.*₹4\d{2}/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /Cheapest: ₹[3-5]\d{2}/ })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("shows Coastal Ferry/Ship, Train, and Flight options for Mumbai to Goa", async ({
    page,
  }) => {
    test.setTimeout(60000);
    const errors: string[] = [];
    page.on("pageerror", (err) => errors.push(err.message));

    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/");

    const fromInput = page.locator("#from-input");
    await fromInput.click();
    await fromInput.fill("Mumbai");
    await expect(page.getByRole("option", { name: /Mumbai/i }).first()).toBeVisible({
      timeout: 15000,
    });
    await page.getByRole("option", { name: /Mumbai/i }).first().click();

    const toInput = page.locator("#to-input");
    await toInput.click();
    await toInput.fill("Goa");
    await expect(page.getByRole("option", { name: /Goa/i }).first()).toBeVisible({
      timeout: 15000,
    });
    const coastalResp = page.waitForResponse(
      (res) =>
        res.url().includes("/api/optimize") &&
        res.status() === 200 &&
        (res.request().postData()?.includes("Goa") ?? false),
    );
    await page.getByRole("option", { name: /Goa/i }).first().click();
    await coastalResp;

    await expect(page.getByRole("button", { name: /Flight.*\(BOM/ }).first()).toBeVisible({
      timeout: 10000,
    });
    await expect(page.getByRole("button", { name: /Express Train/ }).first()).toBeVisible();
    await expect(page.getByRole("button", { name: /Ferry \/ Ship/ })).toBeVisible();

    await expect(page.getByText("First vehicle from your location")).toBeVisible();
    const filterGroup = page.getByRole("group", { name: "Filter routes by first vehicle" });
    // Only modes with matching routes should be shown (reducing clutter)
    for (const label of ["All", "Bus", "Bike", "Cab / Car"]) {
      await expect(filterGroup.getByRole("button", { name: label, exact: true })).toBeVisible();
    }
    // Modes without any matching first-vehicle routes in Mumbai -> Goa must be hidden
    for (const label of ["Metro", "MMTS", "Auto", "Walk"]) {
      await expect(filterGroup.getByRole("button", { name: label, exact: true })).toHaveCount(0);
    }

    // Verify top-two ordering: card 0 is Quickest, card 1 is Cheapest when distinct
    const cards = page.locator("complementary, aside").locator('button[aria-pressed]').filter({ hasText: /₹/ });
    if ((await cards.count()) >= 2) {
      await expect(cards.nth(0)).toContainText("Quickest");
      await expect(cards.nth(1)).toContainText("Cheapest");
    }

    // Verify clicking the active Train or Bike tab filters cleanly
    const trainChip = filterGroup.getByRole("button", { name: "Train", exact: true });
    if ((await trainChip.count()) > 0) {
      await trainChip.click();
    } else {
      await filterGroup.getByRole("button", { name: "Bike", exact: true }).click();
    }
    await expect(page.getByRole("button", { name: /Express Train/ }).first()).toBeVisible();
    await filterGroup.getByRole("button", { name: "All", exact: true }).click();

    await expect(page.getByRole("button", { name: "Pin From" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Pin To" })).toBeVisible();
    expect(errors).toEqual([]);
  });
});
