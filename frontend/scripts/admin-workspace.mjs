import { chromium } from 'playwright-core'
import fs from 'node:fs'
const base = 'http://127.0.0.1:18137'
const dest = process.argv[2]
fs.mkdirSync(dest, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const context = await browser.newContext({
  colorScheme: 'light',
  reducedMotion: 'reduce',
})
try {
  const health = await context.request.get(base + '/health', {
    maxRedirects: 0,
  })
  if (health.headers()['x-uth-fixture'] !== 'admin-workspace')
    throw Error('Start scripts/admin_workspace_fixture.py first')
  const login = await context.request.post(base + '/api/auth/login', {
    headers: { Origin: base, 'X-Requested-With': 'LibraryAssistant' },
    data: { email: 'admin@example.org', password: 'LibraryTest!2048' },
  })
  if (!login.ok()) throw Error('Login ' + login.status())
  if (process.argv.includes('--cold')) {
    const samples = []
    const storageState = await context.storageState()
    for (let i = 0; i < 5; i++) {
      const page = await browser.newPage({
        storageState,
        viewport: { width: 1366, height: 768 },
        reducedMotion: 'reduce',
      })
      const started = Date.now()
      await page.goto(base + '/#admin', { waitUntil: 'domcontentloaded' })
      await page
        .getByText('Tài nguyên máy chủ', { exact: true })
        .first()
        .waitFor({ timeout: 8000 })
      await page.evaluate(() => document.fonts.ready)
      await page.evaluate(
        () =>
          new Promise((resolve) =>
            requestAnimationFrame(() => requestAnimationFrame(resolve)),
          ),
      )
      const ms = Date.now() - started
      const requests = await page.evaluate(() =>
        performance
          .getEntriesByType('resource')
          .filter((r) => r.name.includes('/api/admin/status'))
          .map((r) => ({
            start: Math.round(r.startTime),
            duration: Math.round(r.duration),
          })),
      )
      if (requests.length !== 1) throw Error('Expected one status request')
      samples.push({ ms, ...requests[0] })
      await page.close()
    }
    fs.writeFileSync(dest + '/cold.json', JSON.stringify(samples, null, 2))
    console.log(samples)
  } else {
    const p = await context.newPage()
    const errors = [],
      calls = [],
      samples = []
    p.on('pageerror', (e) => errors.push(e.message))
    p.on('console', (m) => {
      if (m.type() === 'error') errors.push(m.text())
    })
    p.on('response', (r) => {
      if (r.status() >= 400) errors.push([r.status(), r.url()])
      if (r.url().includes('/api/admin/'))
        calls.push(r.url().split('/api/admin/')[1])
    })
    const mobile = process.argv.includes('--mobile')
    const heights = {
      320: 640,
      360: 800,
      390: 844,
      430: 932,
      768: 1024,
      1366: 768,
      1920: 1080,
    }
    for (const width of mobile
      ? [320, 360, 390, 430]
      : [1366, 390, 768, 1920]) {
      await p.setViewportSize({ width, height: heights[width] })
      let start = Date.now(),
        count = calls.length
      await p.goto(base + '/?size=' + width + '#admin', {
        waitUntil: 'domcontentloaded',
      })
      for (const id of [
        'status',
        'knowledge',
        'books',
        'circulation',
        'users',
        'renewals',
        'feedback',
        'gaps',
        'tasks',
        'schedules',
        'jobs',
        'sync',
        'audit',
      ]) {
        if (id !== 'status') {
          start = Date.now()
          count = calls.length
          const select = p.locator('.mobile-admin-jump select')
          if (await select.isVisible()) await select.selectOption(id)
          else
            await p
              .locator('.admin-sidebar-nav a[href="#admin/' + id + '"]')
              .click({ timeout: 4000 })
        }
        const panel = p.locator('#panel-' + id)
        await panel.waitFor({ timeout: 7000 })
        await p.waitForFunction(
          (id) => {
            const el = document.getElementById('panel-' + id)
            return (
              el &&
              el.children.length > 1 &&
              !el.querySelector(
                '.loading-state,.admin-skeleton,[aria-busy="true"]',
              )
            )
          },
          id,
          { timeout: 6500 },
        )
        await p.evaluate(() => document.fonts.ready)
        await p.evaluate(
          () =>
            new Promise((r) =>
              requestAnimationFrame(() => requestAnimationFrame(r)),
            ),
        )
        const ms = Date.now() - start
        await p.waitForTimeout(160)
        const extra = await p.evaluate(
          () => document.documentElement.scrollWidth - innerWidth,
        )
        const sample = { width, id, ms, extra, calls: calls.slice(count) }
        samples.push(sample)
        if (mobile) {
          sample.clipped = await panel
            .locator(
              '.mobile-records, .catalog-admin-toolbar button, .ops-jump, .section-heading button',
            )
            .evaluateAll((nodes) =>
              nodes
                .filter(
                  (n) => n.clientWidth && n.scrollWidth > n.clientWidth + 2,
                )
                .map((n) => n.className),
            )
          if (['books', 'knowledge'].includes(id)) {
            const first = panel.locator('.knowledge-card').first()
            await first.waitFor()
            sample.firstRecordY = Math.round((await first.boundingBox()).y)
            if (sample.firstRecordY >= heights[width])
              throw Error('First record below fold')
          }
        }
        await p.screenshot({ path: dest + '/' + id + '-' + width + '.png' })
        if (mobile && ['knowledge', 'books'].includes(id)) {
          const toggle = panel.locator('.mobile-tools-toggle')
          await toggle.click()
          await panel.getByRole('button', { name: 'Nhập từ tệp' }).waitFor()
          await toggle.click()
          await panel
            .getByRole('button', {
              name: id === 'books' ? 'Thêm tài liệu' : 'Thêm tri thức',
            })
            .click()
          await p.locator('dialog[open]').waitFor()
          await p.setViewportSize({ width, height: 390 })
          const field = p.locator('dialog[open] input[name="title"]')
          await field.fill('Kiểm tra trên điện thoại')
          await field.scrollIntoViewIfNeeded()
          await p.screenshot({
            path: dest + '/form-' + id + '-' + width + '.png',
          })
          await p.keyboard.press('Escape')
          await p.locator('dialog[open]').waitFor({ state: 'hidden' })
          await p.setViewportSize({ width, height: heights[width] })
          if (id === 'books') {
            await panel.getByRole('button', { name: 'Trang sau' }).click()
            await panel
              .locator('.pagination')
              .getByText(/^Trang 2 /)
              .waitFor({ timeout: 5000 })
            await p.waitForFunction(
              () => document.activeElement?.classList.contains('ops-summary'),
              null,
              { timeout: 5000 },
            )
            const first = await panel
              .locator('.knowledge-card')
              .first()
              .boundingBox()
            if (first.y < 54 || first.y >= heights[width])
              throw Error('First result outside viewport after pagination')
          }
        }
        fs.writeFileSync(
          dest + '/metrics.json',
          JSON.stringify({ errors, samples }, null, 2),
        )
        console.log(width, id, ms, extra, calls.length - count)
      }
    }
    if (!mobile && !process.argv.includes('--baseline')) {
      p.setDefaultTimeout(5000)
      await p.keyboard.press('Control+k')
      await p
        .getByRole('combobox', { name: 'Tên hoặc nghiệp vụ' })
        .fill('qua han')
      await p.keyboard.press('Enter')
      await p.locator('#panel-circulation').waitFor()
      await p.locator('.admin-sidebar-nav a[href="#admin/books"]').click()
      await p.getByLabel('Tìm trong danh mục quản trị').fill('Logistics')
      await p.getByRole('button', { name: 'Tìm danh mục' }).click()
      // The first matching title also appears before filtering. Verify the actual result count.
      await p.getByText('7.000 tài liệu khớp “Logistics”', { exact: true }).waitFor()
      await p
        .getByText('Quản trị Logistics · Tập 27996', { exact: true })
        .first()
        .waitFor()
      await p.getByRole('button', { name: 'Trang sau' }).click()
      await p.getByText('Trang 2 / 350', { exact: true }).waitFor()
      await p
        .getByText('Quản trị Logistics · Tập 27916', { exact: true })
        .first()
        .waitFor()
      await p.locator('.admin-sidebar-nav a[href="#admin/knowledge"]').click()
      await p.getByRole('button', { name: 'Thêm tri thức' }).click()
      const title = 'Đối chiếu thử ' + Date.now()
      for (const [field, value] of Object.entries({
        title,
        question: title + '?',
        answer: 'Nội dung thử nghiệm',
        source_title: 'Tài liệu thử',
        source_url: 'https://example.org/fixture',
      })) {
        await p.locator('dialog [name="' + field + '"]').fill(value)
      }
      await p.getByRole('button', { name: 'Lưu mục tri thức' }).click()
      await p.getByLabel('Tìm trong kho tri thức').fill(title)
      await p.getByText(title, { exact: true }).first().waitFor()
      await p.getByText('Bản nháp', { exact: true }).first().waitFor()
      console.log('PASS keyboard, search, pagination, draft')
    }
    fs.writeFileSync(
      dest + '/metrics.json',
      JSON.stringify({ errors, samples }, null, 2),
    )
    if (errors.length || samples.some((s) => s.extra || s.clipped?.length))
      throw Error(JSON.stringify(errors) + ' Check metrics.json for overflow')
  }
} finally {
  await browser.close()
}
