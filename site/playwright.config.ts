import { defineConfig, devices } from '@playwright/test';

const server = 'http://localhost:4329';

export default defineConfig({
  testDir: 'tests',
  fullyParallel: true,
  workers: '75%',
  forbidOnly: Boolean(process.env.CI),
  reporter: 'list',
  use: { ...devices['Desktop Chrome'], baseURL: server, colorScheme: 'light', trace: 'retain-on-failure' },
  webServer: {
    // Without --ignore-lock Astro moves the preview to the background when an agent runs it, and the server counts as dead.
    command: 'astro preview --port 4329 --ignore-lock',
    url: `${server}/toolkit/`,
  },
});
