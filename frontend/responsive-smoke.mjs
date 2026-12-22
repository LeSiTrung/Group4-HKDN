import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'
import { join } from 'node:path'
import { mkdir } from 'node:fs/promises'

const { UI_SMOKE_PASSWORD, UI_SMOKE_DIR, UI_SMOKE_PORT } = process.env
assert.ok(UI_SMOKE_PASSWORD && UI_SMOKE_DIR && /^\d+$/.test(UI_SMOKE_PORT), 'Start via scripts/check_responsive.py')
const origin = 'http://127.0.0.1:' + UI_SMOKE_PORT
await mkdir(UI_SMOKE_DIR, { recursive: true })
const browser = await chromium.launch({
  ...(process.env.UI_SMOKE_CHROMIUM ? { executablePath: process.env.UI_SMOKE_CHROMIUM } : { channel: 'chrome' }),
  headless: true,
})
try {
  console.log('Chrome', browser.version())
  for (const [width, height] of [[390, 844], [768, 1024], [1440, 900]]) {
    const page = await browser.newPage({
      viewport: { width, height }, hasTouch: width < 1024, isMobile: width < 1024,
      colorScheme: width === 768 ? 'dark' : 'light', reducedMotion: 'reduce',
    })
    page.setDefaultTimeout(10000)
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    await page.route('**/*', route => {
      const url = new URL(route.request().url())
      if (url.origin === origin) return route.continue()
      errors.push('external request to ' + url.origin)
      return route.abort()
    })
    async function capture(view) {
      await page.evaluate(() => document.fonts.ready)
      await page.screenshot({ path: join(UI_SMOKE_DIR, width + '-' + view + '.png'), animations: 'disabled' })
      const overflow = await page.evaluate(() => Array.from(document.querySelectorAll(
        'html, .main-shell, .main-content, .chat-scroll, .content-page, .topbar, .topbar-title, .composer, .starter-card, .kpi-card, .catalog-card'
      )).filter(el => el.scrollWidth > el.clientWidth + 1).map(el => [el.className, el.scrollWidth - el.clientWidth]))
      assert.deepEqual(overflow, [], width + ' ' + view + ' overflow')
      console.log('PASS', width, view)
    }
    await page.goto(origin + '/#chat')
    await page.locator('.welcome-photo').evaluate(el => el.decode())
    if (width < 1024) {
      assert.equal(await page.locator('#chat-question').getAttribute('enterkeyhint'), 'enter')
      assert.equal(await page.locator('.composer-hint kbd').count(), 0)
      const send = await page.locator('.send-button').boundingBox()
      assert.ok(send.width >= 44 && send.height >= 44)
    }
    await capture('chat')
    await page.locator('#chat-question').fill('Làm thế nào để tra cứu sách tại thư viện?')
    await page.getByRole('button', { name: 'Gửi câu hỏi' }).click()
    await page.locator('.message.assistant:not(.streaming-preview) .message-content').waitFor()
    await page.locator('.guide-preview img').first().evaluate(el => el.decode())
    await capture('answer')
    await page.locator((width < 701 ? '.mobile-nav' : '.sidebar') + ' a[href="#catalog"]').click()
    await page.locator('input[enterkeyhint=search]').fill('Olympic')
    await page.getByRole('button', { name: 'Tra cứu', exact: true }).click()
    await page.locator('.catalog-card').first().waitFor()
    await capture('catalog')
    await page.getByRole('button', { name: width < 701 ? 'Mở đăng nhập' : 'Đăng nhập / Đăng ký' }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Email', { exact: true }).fill('admin@example.test')
    await dialog.getByLabel('Mật khẩu', { exact: true }).fill(UI_SMOKE_PASSWORD)
    await dialog.getByRole('button', { name: 'Đăng nhập', exact: true }).click()
    await page.locator('.kpi-card').first().waitFor()
    await page.getByText('Tổng tài khoản', { exact: true }).waitFor()
    await capture('admin')
    // Staff get the section picker up to 960 px; readers keep the sidebar from 701 px.
    if (width <= 960) await page.getByLabel('Chuyển mục quản trị').selectOption('users')
    else await page.locator('.admin-sidebar-nav a[href="#admin/users"]').click()
    await page.locator('.users-kpi-grid').waitFor()
    await capture('users')
    assert.deepEqual(errors, [])
    await page.close()
  }
} finally {
  await browser.close()
}
