import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",

  // The app is a single-user simulation backed by one SQLite file, so two
  // specs running at once would trade against each other's cash. One worker,
  // no intra-file parallelism, and files that sort in run order (01-, 02-, ...).
  fullyParallel: false,
  workers: 1,

  // Generous per-test budget: several specs seed state through the API and
  // then wait on the 500ms price stream. Nothing here sleeps, so a healthy
  // run finishes well inside this.
  timeout: 60_000,
  expect: { timeout: 10_000 },

  // No retries on purpose: a test that only passes on the second attempt is a
  // bug report, not a pass.
  retries: 0,
  reporter: "list",

  use: {
    // test/docker-compose.test.yml sets BASE_URL=http://app:8000, because
    // inside the Playwright container "localhost" is that container. The
    // fallback is for a host-side run against a published port 8000.
    baseURL: process.env.BASE_URL ?? "http://localhost:8000",
    headless: true,
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
    actionTimeout: 10_000,
    navigationTimeout: 20_000,
  },

  // No `webServer` block: docker-compose.test.yml owns the app's lifecycle and
  // gates the suite on the /api/health healthcheck.

  projects: [
    {
      name: "chromium",
      use: { browserName: "chromium" },
    },
  ],
});
