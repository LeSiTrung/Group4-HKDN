import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'
import fs from 'node:fs'

const base = 'http://127.0.0.1:18137'
const dest = process.argv[2]
fs.mkdirSync(dest, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const context = await browser.newContext({
  reducedMotion: 'reduce',
  colorScheme: 'light',
})
const page = await context.newPage()
const errors = []
page.setDefaultTimeout(6000)
page.on('pageerror', (e) => errors.push(e.message))
page.on('response', (r) => {
  if (r.status() >= 400) errors.push([r.url(), r.status()])
})
try {
  const health = await context.request.get(base + '/health', {
    maxRedirects: 0,
  })
  assert.equal(health.headers()['x-uth-fixture'], 'admin-workspace')
  const login = await context.request.post(base + '/api/auth/login', {
    headers: { Origin: base, 'X-Requested-With': 'LibraryAssistant' },
    data: { email: 'admin@example.org', password: 'LibraryTest!2048' },
  })
  assert.equal(login.ok(), true)
  const button = (name) => page.getByRole('button', { name, exact: true })

  for (const width of [390, 1366]) {
    const id = 'Bientap' + Date.now()
    const source = 'https://example.org/' + id
    const csv = [
      'Mã sách;Tên riêng;Tác giả;Năm xuất bản;URL nguồn;Xuất bản',
      'UTH01;' + id + ';Nguyễn An;202O;' + source + ';Có',
      'UTH02;' + id + ' B;Trần Mai;2024;' + source + '-b;Không',
    ].join('\r\n')
    await page.setViewportSize({ width, height: 844 })
    await page.goto(base + '/#admin/books')
    if (width === 390) await button('Nhập tài liệu').click()
    await button('Nhập từ tệp').click()
    await page.locator('dialog input[type=file]').setInputFiles({
      name: 'danh-muc.csv',
      mimeType: 'text/csv',
      buffer: Buffer.from(csv),
    })
    await button('Phân tích & Xem trước').click()
    const columns = page.locator('.book-columns')
    await columns.getByText('VD: ' + id, { exact: false }).waitFor()
    await columns.getByLabel(/Tên riêng/).selectOption('title')
    await columns.scrollIntoViewIfNeeded()
    await page.screenshot({ path: dest + '/columns-' + width + '.png' })
    await button('Áp dụng và phân tích lại').click()
    await page.getByText('Xác nhận nhập (1 mục)', { exact: true }).waitFor()
    await button('Đến dòng lỗi đầu tiên').click()
    const row = page.locator('.import-preview-card').first()
    await row.getByLabel('Năm xuất bản').fill('2020')
    await button('Xác nhận nhập (2 mục)').waitFor()
    await page.getByRole('button', { name: /^Tất cả \(2\)/ }).click()
    await page.getByLabel('Tìm trong bản xem trước').fill('nguyen an')
    assert.equal(await page.locator('.import-preview-card').count(), 1)
    await row.scrollIntoViewIfNeeded()
    await page.screenshot({ path: dest + '/review-' + width + '.png' })
    const overflow = await page
      .locator('dialog .modal-body')
      .evaluate((el) => el.scrollWidth - el.clientWidth)
    assert.equal(overflow, 0)
    const response = page.waitForResponse((r) =>
      r.url().endsWith('/books/import/batch'),
    )
    await button('Xác nhận nhập (2 mục)').click()
    assert.equal((await (await response).json()).imported, 2)
    const result = await context.request.get(base + '/api/admin/books?q=' + id)
    const { items } = await result.json()
    assert.equal(items.length, 2)
    const saved = items.find((book) => book.source_url === source)
    assert.equal(saved.title, id)
    assert.equal(saved.year, '2020')
    assert.equal(saved.author, 'Nguyễn An')
    assert.ok(items.every((book) => !book.published))
    console.log(
      'PASS',
      width,
      'books CSV mapping, samples, year correction, accented search, draft readback',
    )
  }

  for (const width of [390, 1366]) {
    const id = 'TriThuc' + Date.now()
    const source = 'https://lic.ut.edu.vn/' + id
    const csv = [
      'Mã câu hỏi;Hỏi đáp;Giải đáp;URL nguồn;Trạng thái;Xuất bản',
      'KH01;Hỏi ' + id + ' 1?;Trả lời chuẩn 1.;' + source + '-1;không rõ;Có',
      'KH02;Hỏi ' + id + ' 2?;Trả lời chuẩn 2.;' + source + '-2;Đã duyệt;Có',
    ].join('\r\n')
    await page.setViewportSize({ width, height: 844 })
    await page.goto(base + '/#admin/knowledge')
    if (width === 390) await button('Công cụ').click()
    await button('Nhập từ tệp').click()
    await page.locator('dialog input[type=file]').setInputFiles({
      name: 'faq-lich.csv',
      mimeType: 'text/csv',
      buffer: Buffer.from(csv),
    })
    await button('Phân tích & Xem trước').click()
    const columns = page.locator('.book-columns')
    await columns.getByText('Cần ghép cột bắt buộc: Câu hỏi', { exact: false }).waitFor()
    await columns.getByLabel(/Hỏi đáp/).selectOption('question')
    await columns.scrollIntoViewIfNeeded()
    if (width === 1366) {
      await page.screenshot({ path: dest + '/knowledge-columns-1366.png' })
    }
    await button('Áp dụng và phân tích lại').click()
    await page.getByText('Xác nhận nhập (1 mục)', { exact: true }).waitFor()
    await button('Đến dòng lỗi đầu tiên').click()
    const row = page.locator('.import-preview-card').first()
    await row.getByLabel('Trạng thái').selectOption('reviewed_public')
    await button('Xác nhận nhập (2 mục)').waitFor()
    if (width === 390) {
      await page.getByRole('button', { name: /^Tất cả \(2\)/ }).click()
      await row.scrollIntoViewIfNeeded()
      await page.screenshot({ path: dest + '/knowledge-review-390.png' })
    }
    const overflow = await page
      .locator('dialog .modal-body')
      .evaluate((el) => el.scrollWidth - el.clientWidth)
    assert.equal(overflow, 0)
    const response = page.waitForResponse((r) =>
      r.url().endsWith('/knowledge/import'),
    )
    await button('Xác nhận nhập (2 mục)').click()
    assert.equal((await (await response).json()).imported, 2)
    const result = await context.request.get(base + '/api/admin/knowledge')
    const allFaq = await result.json()
    const saved = allFaq.filter((faq) => faq.question.includes(id))
    assert.equal(saved.length, 2)
    assert.ok(saved.every((faq) => !faq.published))
    console.log(
      'PASS',
      width,
      'knowledge CSV mapping, status correction, draft readback',
    )
  }

  assert.deepEqual(errors, [])
} catch (error) {
  await page.screenshot({ path: dest + '/error.png' })
  throw error
} finally {
  await browser.close()
}
