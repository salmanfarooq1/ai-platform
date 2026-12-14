import { expect, test } from '@playwright/test'
import { readState, signIn } from './fixtures'

interface ProxyState {
  api_key: string
  reader_key: string
  client_principal: string
  test_agent: string
}
function proxyState() {
  return readState('gateway-proxy/state.json') as unknown as ProxyState
}

test('operator registers stops and inspects a governed test request', async ({ page, context }) => {
  const state = proxyState()
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  await signIn(page, state.api_key)
  await page.goto('/app/agents')
  await expect(page.getByRole('heading', { name: 'Agents', exact: true })).toBeVisible()
  await page.getByRole('combobox', { name: 'Principal', exact: true }).selectOption({ label: 'Client agent (service)' })
  await page.getByLabel('Cost centre (optional)').fill('proof')
  await page.getByRole('button', { name: 'Register agent' }).click()
  await expect(page.getByText('Agent registered.', { exact: true })).toBeVisible()

  await page.goto('/app/gateway/test')
  await page.getByRole('button', { name: 'Create test credential' }).click()
  await page.getByRole('button', { name: 'Run probe' }).click()
  await expect(page.getByText('Receipt verified.', { exact: true })).toBeVisible()
  await expect(page.getByRole('list', { name: 'Stages' })).toBeVisible()
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toContain('ggt_')

  await page.goto('/app/agents')
  await page.getByRole('row').filter({ hasText: state.test_agent }).getByRole('button', { name: 'Stop agent' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Stop agent' }).click()
  await expect(page.getByRole('row').filter({ hasText: state.test_agent })).toContainText('Stopped')
  await page.goto('/app/gateway/test')
  await expect(page.getByRole('button', { name: 'Run probe' })).toBeDisabled()
  await page.getByRole('button', { name: 'Create test credential' }).click()
  await page.getByRole('button', { name: 'Run probe' }).click()
  await expect(page.getByText('Receipt verified.', { exact: true })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Gateway Test receipt' })).toContainText('agent_stopped')

  await page.goto('/app/gateway/connect')
  await page.getByRole('button', { name: 'Copy client setup' }).click()
  await expect(page.getByText('Client setup copied.', { exact: true })).toBeVisible()
  const clipboard = await page.evaluate(() => navigator.clipboard.readText())
  expect(clipboard).toContain('Bearer <issuer-access-token>')
  expect(clipboard).not.toContain('ggt_')

  await page.goto('/app/gateway/models')
  await expect(page.getByRole('table', { name: 'Public model routes' })).toContainText('Closed')
  await page.goto('/app/usage')
  await expect(page.getByRole('table', { name: 'Gateway model usage by cost centre' })).toContainText('browser')
})

test('audit scope cannot open operator controls', async ({ page }) => {
  await signIn(page, proxyState().reader_key)
  await page.goto('/app/gateway/test')
  await expect(page.getByRole('alert')).toContainText('A tenant administrator can open this page.')
  await expect(page.getByRole('button', { name: 'Create test credential' })).toHaveCount(0)
  await expect(page.getByRole('link', { name: 'MCP registry' })).toHaveCount(0)
  await page.getByRole('link', { name: 'Models and providers' }).click()
  await expect(page.getByRole('table', { name: 'Public model routes' })).toContainText('gateway-chat')
})
