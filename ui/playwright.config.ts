import { accessSync, constants } from 'node:fs'
import { delimiter, join } from 'node:path'
import { defineConfig, devices } from '@playwright/test'

// Cross-stack tests: the real API with LLM and embedding fakes (scripts/e2e/serve.py), real Postgres and Redis,
// and the built UI served by `vite preview`, which proxies /v1 to the API so cookies are same-site.
// Run `npm run build` first (the `npm run e2e` script does).
// Postgres and Redis must be up: `docker compose up -d postgres redis`.
// Chromium comes from PLAYWRIGHT_BROWSERS_PATH. Playwright is pinned to the version that matches /opt/pw-browsers here.
const API_PORT = Number(process.env.E2E_API_PORT_BASE ?? 8000)
if (!Number.isInteger(API_PORT) || API_PORT < 1024 || API_PORT > 65531) {
  throw new Error('E2E_API_PORT_BASE must leave room for five loopback API ports')
}
const UI_PORT = 4173
// A second API in MODE=public-preview, for the read-only preview test.
const PREVIEW_API_PORT = API_PORT + 1
const PREVIEW_UI_PORT = 4174
// Gateway-only edition for module boundary journeys.
const GATEWAY_API_PORT = API_PORT + 2
const GATEWAY_UI_PORT = 4175
const SHOWCASE_API_PORT = API_PORT + 3
const SHOWCASE_UI_PORT = 4176
const PROXY_API_PORT = API_PORT + 4
const PROXY_UI_PORT = Number(process.env.E2E_GATEWAY_UI_PORT ?? 4177)
if (!Number.isInteger(PROXY_UI_PORT) || PROXY_UI_PORT < 1024 || PROXY_UI_PORT > 65535) {
  throw new Error('E2E_GATEWAY_UI_PORT must be a loopback port number from 1024 to 65535')
}
const chromiumPath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH
const chromiumOptions = chromiumPath ? { executablePath: chromiumPath } : {}
function resolvePoetry(): string {
  const requested = process.env.POETRY || 'poetry'
  const candidates = requested.includes('/') ? [requested] : (process.env.PATH || '').split(delimiter).map((dir) => join(dir, requested))
  for (const candidate of candidates) {
    try { accessSync(candidate, constants.X_OK); return candidate } catch { /* try the next PATH entry */ }
  }
  throw new Error(`Poetry executable not found: ${requested}`)
}
const poetry = `'${resolvePoetry().replace(/'/g, "'\\''")}'`
const showcaseOnly = process.argv.some((arg) => arg === '--project=showcase-m0' || arg === 'showcase-m0')

const proxyOnly = process.argv.includes('--project=gateway-proxy')
const proxyServers = [
  {
    command: `${poetry} run python scripts/e2e/serve.py --gateway-proxy --port ${PROXY_API_PORT} --state-dir ui/e2e/.state/gateway-proxy`,
    cwd: '..',
    url: `http://127.0.0.1:${PROXY_API_PORT}/v1/health`,
    timeout: 180_000,
  },
  {
    command: `npx vite preview --host 127.0.0.1 --port ${PROXY_UI_PORT} --strictPort`,
    env: { API_URL: `http://127.0.0.1:${PROXY_API_PORT}` },
    url: `http://127.0.0.1:${PROXY_UI_PORT}/`,
    timeout: 60_000,
  },
]

export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [['list'], ['json', { outputFile: 'test-results/results.json' }]],
  use: {
    baseURL: `http://127.0.0.1:${UI_PORT}`,
    trace: 'retain-on-failure',
    launchOptions: chromiumOptions,
  },
  projects: [
    // Signs in once through the real sign-in screen and saves the cookie. Sign-in is rate limited by client IP
    // (10 a minute), so the other tests reuse this session instead of signing in again.
    { name: 'setup', testMatch: /auth\.setup\.ts/ },
    {
      name: 'chromium',
      dependencies: ['setup'],
      testIgnore: /auth\.setup\.ts|showcase-m0\.spec\.ts|gateway-proxy\.spec\.ts|mcp-registry\.spec\.ts/,
      use: {
        ...devices['Desktop Chrome'],
        storageState: 'e2e/.state/auth.json',
        // Software WebGL, so the landing hero can load in headless Chromium.
        launchOptions: { ...chromiumOptions, args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] },
      },
    },
    {
      name: 'gateway-proxy',
      testMatch: /gateway-proxy\.spec\.ts|mcp-registry\.spec\.ts/,
      use: { ...devices['Desktop Chrome'], baseURL: `http://127.0.0.1:${PROXY_UI_PORT}`, trace: 'off' },
    },
    {
      name: 'showcase-m0',
      testMatch: /showcase-m0\.spec\.ts/,
      use: { ...devices['Desktop Chrome'], baseURL: `http://127.0.0.1:${SHOWCASE_UI_PORT}`, storageState: { cookies: [], origins: [] }, trace: 'off' },
    },
  ],
  webServer: proxyOnly ? proxyServers : showcaseOnly ? [
    {
      command: `${poetry} run python scripts/e2e/serve.py --reference-company --enabled-modules gateway --port ${SHOWCASE_API_PORT} --state-dir ui/e2e/.state/showcase-m0`,
      cwd: '..',
      url: `http://127.0.0.1:${SHOWCASE_API_PORT}/v1/health`,
      timeout: 180_000,
      reuseExistingServer: false,
    },
    {
      command: `npx vite preview --host 127.0.0.1 --port ${SHOWCASE_UI_PORT} --strictPort`,
      env: { API_URL: `http://127.0.0.1:${SHOWCASE_API_PORT}` },
      url: `http://127.0.0.1:${SHOWCASE_UI_PORT}/`,
      timeout: 60_000,
      reuseExistingServer: false,
    },
  ] : [
    ...proxyServers,
    {
      command: `${poetry} run python scripts/e2e/serve.py --port ${API_PORT}`,
      cwd: '..',
      url: `http://127.0.0.1:${API_PORT}/v1/health`,
      timeout: 180_000,
      reuseExistingServer: !!process.env.E2E_REUSE,
    },
    {
      command: `npx vite preview --host 127.0.0.1 --port ${UI_PORT} --strictPort`,
      env: { API_URL: `http://127.0.0.1:${API_PORT}` },
      url: `http://127.0.0.1:${UI_PORT}/`,
      timeout: 60_000,
      reuseExistingServer: !!process.env.E2E_REUSE,
    },
    {
      command: `${poetry} run python scripts/e2e/serve.py --preview --port ${PREVIEW_API_PORT} --state-dir ui/e2e/.state/preview`,
      cwd: '..',
      url: `http://127.0.0.1:${PREVIEW_API_PORT}/v1/health`,
      timeout: 180_000,
      reuseExistingServer: !!process.env.E2E_REUSE,
    },
    {
      command: `npx vite preview --host 127.0.0.1 --port ${PREVIEW_UI_PORT} --strictPort`,
      env: { API_URL: `http://127.0.0.1:${PREVIEW_API_PORT}` },
      url: `http://127.0.0.1:${PREVIEW_UI_PORT}/`,
      timeout: 60_000,
      reuseExistingServer: !!process.env.E2E_REUSE,
    },
    {
      command: `${poetry} run python scripts/e2e/serve.py --enabled-modules gateway --port ${GATEWAY_API_PORT} --state-dir ui/e2e/.state/gateway`,
      cwd: '..',
      url: `http://127.0.0.1:${GATEWAY_API_PORT}/v1/health`,
      timeout: 180_000,
      reuseExistingServer: !!process.env.E2E_REUSE,
    },
    {
      command: `npx vite preview --host 127.0.0.1 --port ${GATEWAY_UI_PORT} --strictPort`,
      env: { API_URL: `http://127.0.0.1:${GATEWAY_API_PORT}` },
      url: `http://127.0.0.1:${GATEWAY_UI_PORT}/`,
      timeout: 60_000,
      reuseExistingServer: !!process.env.E2E_REUSE,
    },
    {
      command: `${poetry} run python scripts/e2e/serve.py --reference-company --enabled-modules gateway --port ${SHOWCASE_API_PORT} --state-dir ui/e2e/.state/showcase-m0`,
      cwd: '..',
      url: `http://127.0.0.1:${SHOWCASE_API_PORT}/v1/health`,
      timeout: 180_000,
      reuseExistingServer: false,
    },
    {
      command: `npx vite preview --host 127.0.0.1 --port ${SHOWCASE_UI_PORT} --strictPort`,
      env: { API_URL: `http://127.0.0.1:${SHOWCASE_API_PORT}` },
      url: `http://127.0.0.1:${SHOWCASE_UI_PORT}/`,
      timeout: 180_000,
      reuseExistingServer: false,
    },
  ],
})
