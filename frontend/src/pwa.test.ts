import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import type { Dashboard, Reminder } from "./lib/api";
import {
  SNAPSHOT_KEY,
  clearSnapshot,
  loadSnapshot,
  offlineBanner,
  registerServiceWorker,
  saveSnapshot,
} from "./lib/pwa";

/**
 * PWA suite (ROADMAP Phase D step 3).
 *
 * Two halves: the offline snapshot is real logic and is tested
 * behaviourally against an in-memory Storage; the manifest and
 * service worker are static files, so — like the mobile suite —
 * their guarantees are asserted at source level (jsdom has no
 * service-worker runtime). A real install/offline pass in a browser
 * is still outstanding and is named as such in the README.
 */

const dashboard: Dashboard = {
  summary: { valid: 1, expiring_soon: 0, urgent: 0, expired: 0 },
  documents: [
    {
      id: 1,
      type: "passport",
      label: "Passport",
      expiry_date: "2028-05-01",
      issue_date: null,
      notes: null,
      status: "valid",
      days_remaining: 500,
      next_reminder_on: "2028-02-01",
    },
  ],
};
const reminders: Reminder[] = [
  {
    id: 7,
    document_id: 1,
    document_label: "Passport",
    offset_days: 90,
    remind_on: "2028-02-01",
    status: "pending",
  },
];

function memoryStorage() {
  const map = new Map<string, string>();
  return {
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => void map.set(k, v),
    removeItem: (k: string) => void map.delete(k),
    raw: () => map.get(SNAPSHOT_KEY) ?? "",
  };
}

describe("offline snapshot", () => {
  it("round-trips the dashboard and reminders with a save time", () => {
    const storage = memoryStorage();
    saveSnapshot(storage, dashboard, reminders, new Date("2026-12-21T10:00:00Z"));
    const snap = loadSnapshot(storage);
    expect(snap?.dashboard).toEqual(dashboard);
    expect(snap?.reminders).toEqual(reminders);
    expect(snap?.savedAt).toBe("2026-12-21T10:00:00.000Z");
  });

  it("never stores credential-shaped fields", () => {
    const storage = memoryStorage();
    saveSnapshot(storage, dashboard, reminders);
    const raw = storage.raw();
    expect(raw).not.toContain("access_token");
    expect(raw).not.toContain("password");
    expect(raw).not.toContain("refresh");
  });

  it("refuses corrupt or wrong-version snapshots instead of guessing", () => {
    const storage = memoryStorage();
    storage.setItem(SNAPSHOT_KEY, "{not json");
    expect(loadSnapshot(storage)).toBeNull();
    storage.setItem(
      SNAPSHOT_KEY,
      JSON.stringify({ version: 99, savedAt: "x", dashboard, reminders }),
    );
    expect(loadSnapshot(storage)).toBeNull();
    storage.setItem(
      SNAPSHOT_KEY,
      JSON.stringify({ version: 1, savedAt: "x", dashboard: { nope: true }, reminders: [] }),
    );
    expect(loadSnapshot(storage)).toBeNull();
  });

  it("clearing (logout) removes the snapshot", () => {
    const storage = memoryStorage();
    saveSnapshot(storage, dashboard, reminders);
    clearSnapshot(storage);
    expect(loadSnapshot(storage)).toBeNull();
  });

  it("banner names the save time and warns the dates may be stale", () => {
    const banner = offlineBanner("2026-12-21T10:00:00.000Z");
    expect(banner).toContain("offline");
    expect(banner).toContain("may have changed");
  });
});

describe("service worker registration", () => {
  it("registers /sw.js when supported and reports false when not", async () => {
    const seen: string[] = [];
    await expect(
      registerServiceWorker({
        serviceWorker: {
          register: async (url: string) => void seen.push(url),
        },
      }),
    ).resolves.toBe(true);
    expect(seen).toEqual(["/sw.js"]);
    await expect(registerServiceWorker({})).resolves.toBe(false);
    await expect(
      registerServiceWorker({
        serviceWorker: {
          register: async () => {
            throw new Error("blocked");
          },
        },
      }),
    ).resolves.toBe(false);
  });
});

const pub = (name: string) =>
  readFileSync(resolve(process.cwd(), "public", name), "utf8");
const html = readFileSync(resolve(process.cwd(), "index.html"), "utf8");

describe("manifest and service-worker guarantees", () => {
  it("manifest is installable: name, standalone, start URL, real icons", () => {
    const manifest = JSON.parse(pub("manifest.webmanifest"));
    expect(manifest.name).toContain("StayValid");
    expect(manifest.display).toBe("standalone");
    expect(manifest.start_url).toBe("/");
    const sizes = manifest.icons.map((i: { sizes: string }) => i.sizes);
    expect(sizes).toContain("192x192");
    expect(sizes).toContain("512x512");
    expect(manifest.icons.some((i: { purpose: string }) => i.purpose === "maskable")).toBe(true);
    for (const icon of manifest.icons) {
      const bytes = readFileSync(resolve(process.cwd(), "public", icon.src.slice(1)));
      expect(bytes.subarray(1, 4).toString()).toBe("PNG");
    }
  });

  it("the shell links the manifest and theme colour", () => {
    expect(html).toContain('rel="manifest"');
    expect(html).toContain('name="theme-color"');
    expect(html).toContain('rel="apple-touch-icon"');
  });

  it("service worker never caches API requests and falls back offline", () => {
    const sw = pub("sw.js");
    expect(sw).toContain('startsWith("/api/")');
    expect(sw).toContain('request.mode === "navigate"');
    expect(sw).toContain('caches.match("/index.html")');
    expect(sw).toContain("stayvalid-shell-v1");
  });

  it("push handling is generic groundwork with no stored payload", () => {
    const sw = pub("sw.js");
    expect(sw).toContain('"push"');
    expect(sw).not.toContain("localStorage");
    expect(sw).not.toContain("fetch(" + '"/');
  });
});
