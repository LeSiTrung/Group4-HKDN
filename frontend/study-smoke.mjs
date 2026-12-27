import { chromium } from 'playwright-core'
import assert from 'node:assert/strict'
import { zipSync, strToU8 } from 'fflate'

const base = 'http://127.0.0.1:' + Number(process.env.UI_SMOKE_PORT || 18091)
const browser = await chromium.launch({
  ...(process.env.UI_SMOKE_CHROMIUM ? { executablePath: process.env.UI_SMOKE_CHROMIUM } : { channel: 'chrome' }),
  headless: true,
})
try {
  for (const width of [390, 1440]) {
    const page = await browser.newPage({ viewport: { width, height: 850 } })
    const errors = []
    page.setDefaultTimeout(10000)
    page.on('pageerror', (err) => errors.push(err.message))
    await page.goto(base + '/#study', { waitUntil: 'domcontentloaded' })
    const click = (name) => page.getByRole('button', { name, exact: true }).click()
    await click('Đọc tệp riêng')
    const input = page.locator('.study input[type=file]')
    const scan = await browser.newPage()
    await scan.setContent('<canvas width="680" height="150"></canvas>')
    await scan.evaluate(() => {
      const ctx = document.querySelector('canvas').getContext('2d')
      ctx.font = '36px Arial'
      ctx.fillText('Thư viện đại học giao thông vận tải', 15, 80)
    })
    const scannedPdf = await scan.pdf({ width: '720px', height: '190px' })
    await scan.close()
    const ocr = page.getByRole('checkbox', { name: /OCR tiếng Việt/ })
    await ocr.check()
    await input.setInputFiles({ name: 'scan.pdf', mimeType: 'application/pdf', buffer: scannedPdf })
    await page.getByText('scan.pdf', { exact: true }).waitFor({ timeout: 30000 })
    await click('Tóm tắt trích đoạn')
    await page
      .locator('.study-grid p')
      .filter({ hasText: /giao thông/i })
      .first()
      .waitFor()
    await click('Xóa tài liệu')
    await ocr.uncheck()
    const xml =
      '<w:document xmlns:w="urn:w"><w:p><w:t>Chuỗi cung ứng trong ngành vận tải biển.</w:t></w:p></w:document>'
    await input.setInputFiles({
      name: 'bai.docx',
      mimeType: 'application/octet-stream',
      buffer: Buffer.from(zipSync({ 'word/document.xml': strToU8(xml) })),
    })
    await page.locator('.study input[maxlength="300"]').fill('chuoi cung ung')
    await click('Tìm đoạn trả lời')
    await page.getByText('Chuỗi cung ứng trong ngành vận tải biển.', { exact: false }).first().waitFor()
    await click('Xóa tài liệu')
    const pdf = await page.pdf()
    await input.setInputFiles({ name: 'study.pdf', mimeType: 'application/pdf', buffer: pdf })
    await page.getByText('study.pdf', { exact: true }).waitFor()
    await click('Tóm tắt trích đoạn')
    await page.locator('.study-grid p').first().waitFor()
    await click('Xóa tài liệu')
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
    await page.keyboard.press('Control+k')
    await page.locator('dialog[open] input[name=term]').fill('Python')
    await page.keyboard.press('Enter')
    await page.waitForURL('**/#catalog?q=Python*')
    await page.goto(base + '/#chat')
    await page.locator('#chat-question').fill('Bản nháp chưa gửi')
    await page.reload({ waitUntil: 'domcontentloaded' })
    await page.waitForFunction(() => document.querySelector('#chat-question')?.value === 'Bản nháp chưa gửi')
    if (width === 1440) {
      await page.route('**/api/chat/stream', route => route.fulfill({ json: {
        status: 'answered', answer: 'Tài liệu tham khảo',
        books: [1, 2].map(id => ({ id, title: 'Giáo trình ' + id, kind: 'books' })),
      } }))
      await page.locator('#chat-question').press('Enter')
      await page.locator('.chat-book-card').nth(1).waitFor()
      await page.getByRole('button', { name: 'Đăng ký mượn' }).first().waitFor()
      for (const size of [768, 390, 320, 1366]) {
        await page.setViewportSize({ width: size, height: 850 })
        const fits = await page.locator('.chat-book-card').evaluateAll(cards => cards.every(card => {
          const bounds = card.getBoundingClientRect()
          return [...card.querySelectorAll('button')].every(button => {
            const rect = button.getBoundingClientRect()
            return rect.left >= bounds.left && rect.right <= bounds.right
          })
        }))
        assert.ok(fits, 'Book actions must stay inside their own card at ' + size)
      }
      await page.setViewportSize({ width: 390, height: 844 })
      await page.route('**/api/chat/stream', route => route.fulfill({
        status: 503, json: { detail: 'Dịch vụ tạm thời gián đoạn.' },
      }))
      await page.getByRole('button', { name: 'Đăng ký mượn' }).first().click()
      await page.getByRole('button', { name: 'Bỏ ngữ cảnh tài liệu' }).waitFor()
      assert.match(await page.locator('#chat-question').inputValue(), /Giáo trình 1/)
      assert.ok(await page.locator('.composer').evaluate(form => {
        const input = form.querySelector('textarea')
        return input.clientWidth > form.clientWidth / 2 && form.scrollWidth <= form.clientWidth
      }), 'A restored book question and its send button must fit on mobile')
    }
    assert.deepEqual(errors, [])
    console.log('PASS Chrome', width)
    await page.close()
  }
} finally {
  await browser.close()
}
