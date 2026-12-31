import { defineConfig } from "@playwright/test";

const production = process.env.E2E_BUILD === "1";
const port = 8089;

export default defineConfig({
  testDir: "./e2e",
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    channel: process.env.E2E_BROWSER || undefined,
  },
  webServer: {
    env: { VITE_API_BASE_URL: "" },
    command: production
      ? `npm run build && npm run preview -- --host 127.0.0.1 --port ${port}`
      : `npm run dev -- --port ${port}`,
    url: `http://127.0.0.1:${port}`,
  },
});
