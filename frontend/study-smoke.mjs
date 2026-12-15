import { chromium } from 'playwright-core'
import assert from 'node:assert/strict'
import { zipSync, strToU8 } from 'fflate'

const base = 'http://127.0.0.1:18091'
const browser = await chromium.launch({ channel: 'chrome', headless: true })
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
    assert.deepEqual(errors, [])
    console.log('PASS Chrome', width)
    await page.close()
  }
} finally {
  await browser.close()
}
