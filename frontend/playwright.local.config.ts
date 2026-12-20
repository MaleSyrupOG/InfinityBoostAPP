import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './local-tests',
  workers: 1,
  forbidOnly: true,
  timeout: 30_000,
  use: {
    baseURL: 'http://127.0.0.1:13000',
    serviceWorkers: 'allow',
    launchOptions: { executablePath: process.env.LOCAL_CHROMIUM },
  },
});
