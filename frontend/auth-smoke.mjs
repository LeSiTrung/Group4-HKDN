import { chromium, webkit } from 'playwright-core'
import assert from 'node:assert/strict'

const browser = process.env.WEBKIT === '1' ? await webkit.launch() : await chromium.launch({
  ...(process.env.UI_SMOKE_CHROMIUM ? { executablePath: process.env.UI_SMOKE_CHROMIUM } : { channel: 'chrome' }),
  headless: true,
})
try {
  for (const [width, height] of [[320, 568], [390, 844], [1440, 900]]) {
    const page = await browser.newPage({ viewport: { width, height }, isMobile: width < 700, hasTouch: width < 700, colorScheme: width === 390 ? 'dark' : 'light' })
    page.setDefaultTimeout(12000)
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.goto(`http://127.0.0.1:${Number(process.env.UI_SMOKE_PORT || 18091)}/#chat`, { waitUntil: 'domcontentloaded' })
    const button = name => page.getByRole('button', { name, exact: true })
    await button(width < 700 ? 'Mở đăng nhập' : 'Đăng nhập / Đăng ký').click()
    const dialog = page.getByRole('dialog')
    const field = name => dialog.getByLabel(name, { exact: true })
    const email = `reader-${width}-${Date.now()}@example.test`
    await field('Email').waitFor()
    assert.ok((await dialog.boundingBox()).height > 300, 'Login must not collapse to its header')
    const submit = await button('Đăng nhập').boundingBox()
    assert.ok(submit.y + submit.height <= height, 'Login should be reachable without scrolling')
    await field('Email').fill(email)
    await field('Mật khẩu').fill('short')
    await button('Đăng nhập').click()
    await dialog.getByText('Email hoặc mật khẩu không đúng.', { exact: true }).waitFor()
    assert.equal(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth && el.querySelector('.modal-body').scrollWidth <= el.querySelector('.modal-body').clientWidth), true)
    await button('Đăng ký').click()
    assert.equal(await field('Email').inputValue(), email)
    assert.equal(await field('Mật khẩu').inputValue(), '')
    await field('Họ và tên').fill('Bạn đọc')
    const password = 'test-only-long-password'
    await field('Mật khẩu').fill(password)
    if (width < 700) await page.setViewportSize({width, height: 338})
    await field('Xác nhận mật khẩu').fill('wrong')
    await button('Tạo tài khoản').click()
    await dialog.getByText('Hai mật khẩu chưa khớp.').waitFor()
    assert.equal(await dialog.evaluate(el => el.getBoundingClientRect().bottom <= window.innerHeight + 1), true)
    await field('Xác nhận mật khẩu').fill(password)
    await button('Tạo tài khoản').click()
    await dialog.waitFor({state:'detached'})
    if (width < 700) {
      await page.setViewportSize({ width, height })
      const nav = page.locator('.mobile-nav')
      for (const view of ['catalog', 'study', 'loans', 'chat']) {
        await nav.locator(`a[href="#${view}"]`).click()
        await nav.locator(`a[href="#${view}"][aria-current]`).waitFor()
        if (view === 'loans') {
          const history = page.getByRole('tab', { name: 'Lịch sử mượn trả' })
          await history.waitFor()
          assert.ok(await history.evaluate(el => el.parentElement.scrollWidth <= el.parentElement.clientWidth),
            'All loan filters should fit without horizontal scrolling')
          await page.getByRole('tab', { name: 'Đang hoạt động' }).press('End')
          assert.equal(await history.getAttribute('aria-selected'), 'true')
        }
        if (view === 'catalog') {
          const filters = page.locator('#catalog-filters')
          const toggle = page.locator('.catalog-filter-toggle')
          await toggle.waitFor()
          assert.equal(await filters.isVisible(), false)
          await toggle.click()
          await filters.waitFor()
          await toggle.click()
          await filters.waitFor({ state: 'hidden' })
        }
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), view)
      }
    }
    if (width === 1440) {
      await page.route('**/api/circulation/loans?*', route => route.fulfill({ json: {
        items: [{
          id: 1, status: 'reserved', can_cancel: true, pickup_by: '2030-01-01',
          book: { id: 1, title: 'Giáo trình phân tích hoạt động kinh doanh vận tải và Logistics' },
        }],
        total: 1, summary: { reserved: 1 },
      } }))
      await page.setViewportSize({ width: 768, height: 1024 })
      await page.locator('aside a[href="#loans"]').click()
      await button('Hủy đăng ký').waitFor()
      assert.ok(await page.locator('.loan-card-body').evaluate(el => el.clientWidth >= 240),
        'The loan slip and actions must leave room for the book title on tablets')
    }
    assert.deepEqual(errors, [])
    console.log('PASS', browser.browserType().name(), width)
    await page.close()
  }
} finally { await browser.close() }
