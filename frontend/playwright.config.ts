import { defineConfig } from "@playwright/test";

/**
 * End-to-end tests (ROADMAP Phase D step 5).
 *
 * Playwright boots the REAL stack — the FastAPI backend on :8000 with a
 * throwaway SQLite database, and the Vite dev server on :5173 proxying
 * /api to it, exactly as a developer runs the app — then drives a real
 * Chromium browser through the student journey. Nothing is mocked: the
 * point is that the wired-together app works, not just its units.
 *
 * Run locally with:  npm run test:e2e
 * (first time:       npx playwright install chromium)
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  expect: { timeout: 10_000 },
  retries: process.env.CI ? 2 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: {
    baseURL: "http://127.0.0.1:5173",
    trace: "retain-on-failure",
  },
  webServer: [
    {
      // Throwaway database file in the backend folder; the suite's
      // sign-ups never touch a developer's real stayvalid.db.
      // The backend's venv when one exists (local dev), else the
      // system python the CI job installed the requirements into.
      command:
        "STAYVALID_DATABASE_URL=sqlite:///./e2e.db sh -c 'if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi; exec $PY -m uvicorn app.main:app --port 8000'",
      cwd: "../backend",
      url: "http://127.0.0.1:8000/health",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
    {
      command: "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
  ],
});
