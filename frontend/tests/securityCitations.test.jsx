// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { pickSafeUrl, safeUrl } from '../src/services/chatApi.js'
import { ExternalLink } from '../src/components/UI.jsx'
import { SafeMarkdown } from '../src/utils/safeMarkdown.jsx'
import { formatCitation } from '../src/utils/citations.js'
import { downloadBlob } from '../src/utils/download.js'
import { BOOKMARKS_STORAGE_KEY, clearBookmarks, getBookmarks, toggleBookmark } from '../src/utils/bookmarks.js'
import Catalog from '../src/components/Catalog.jsx'
import BookDetails from '../src/components/BookDetails.jsx'
import Loans from '../src/components/Loans.jsx'
import CirculationActionCard from '../src/components/CirculationActionCard.jsx'
import KnowledgeGapAdmin from '../src/components/KnowledgeGapAdmin.jsx'

const jsonResp = (value, ok = true, status = 200) => ({ ok, status, json: async () => value })

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async () => jsonResp({})))
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
  Element.prototype.scrollIntoView = vi.fn()
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  localStorage.clear()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  localStorage.clear()
})

describe('safeUrl and pickSafeUrl (https-only hardening)', () => {
  it('accepts valid https:// URLs including long queries, fragments, unicode, and balanced parentheses verbatim', () => {
    const longUrl = 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=987654&tab=holdings&query=l%E1%BA%ADp%20tr%C3%ACnh&filter=year_2025&extra=' + 'x'.repeat(320) + '#copy-2'
    expect(safeUrl(longUrl)).toBe(longUrl)

    const trimmed = safeUrl('   https://lic.ut.edu.vn/noi-quy?page=1#muon-sach   ')
    expect(trimmed).toBe('https://lic.ut.edu.vn/noi-quy?page=1#muon-sach')

    const wiki = 'https://en.wikipedia.org/wiki/Python_(programming_language)'
    expect(safeUrl(wiki)).toBe(wiki)

    const unicodeUrl = safeUrl('https://lic.ut.edu.vn/tài-liệu?q=tiếng+việt#chương-1')
    expect(unicodeUrl).toBe('https://lic.ut.edu.vn/t%C3%A0i-li%E1%BB%87u?q=ti%E1%BA%BFng+vi%E1%BB%87t#ch%C6%B0%C6%A1ng-1')

    expect(safeUrl('HTTPS://LIC.UT.EDU.VN/path/@library?contact=lib@ut.edu.vn')).toBe('https://lic.ut.edu.vn/path/@library?contact=lib@ut.edu.vn')
  })

  it('rejects http:, protocol-relative, credential, dangerous scheme, control-char, and malformed URLs', () => {
    const rejected = [
      'http://lic.ut.edu.vn/',
      'HTTP://opacthuvien.ut.edu.vn/opac/',
      '//evil.example/phish',
      '///evil.example/phish',
      '\\evil.example/phish',
      '\\\\evil.example/phish',
      'https:///evil.example/phish',
      'https:\\\\evil.example/phish',
      'https:/evil.example/phish',
      'https:evil.example/phish',
      'https://user:pass@evil.example/path',
      'https://user@evil.example/path',
      'https://@evil.example/path',
      'https://:@evil.example/path',
      'https://lic.ut.edu.vn\\@evil.example/path',
      'javascript:alert(1)',
      'JAVASCRIPT:alert(1)',
      '  javascript:alert(1)',
      'java\tscript:alert(1)',
      'data:text/html,<script>alert(1)</script>',
      'vbscript:msgbox(1)',
      'file:///etc/passwd',
      'blob:https://lic.ut.edu.vn/1234',
      'ftp://files.ut.edu.vn/doc.pdf',
      '\x00https://lic.ut.edu.vn/',
      '\thttps://lic.ut.edu.vn/',
      '\r\nhttps://lic.ut.edu.vn/',
      'https://lic.ut.edu.vn/\x00foo',
      'https://lic.ut.edu.vn/\nSet-Cookie:a=1',
      'https://lic.ut.edu.vn/\x1fpath',
      'https://lic.ut.edu.vn/\x7fpath',
      '',
      '   ',
      'https://',
      'https://bad host/path',
      null,
      undefined,
      123,
      {},
    ]
    for (const candidate of rejected) {
      expect(safeUrl(candidate), `Expected rejection for ${JSON.stringify(candidate)}`).toBeUndefined()
    }
  })

  it('pickSafeUrl selects the first safe https:// URL and falls back past unsafe candidates', () => {
    expect(pickSafeUrl('http://insecure.example/1', 'https://lic.ut.edu.vn/book/1')).toBe('https://lic.ut.edu.vn/book/1')
    expect(pickSafeUrl('javascript:alert(1)', 'https://user:pass@evil.example/', 'https://opacthuvien.ut.edu.vn/opac/1')).toBe('https://opacthuvien.ut.edu.vn/opac/1')
    expect(pickSafeUrl('http://insecure.example/1', '//evil.example/2')).toBeUndefined()
  })
})

describe('ExternalLink security & inert fallback', () => {
  it('renders https links with enforced target="_blank" and rel="noopener noreferrer"', () => {
    const href = 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=42&lang=vi#details'
    render(<ExternalLink href={href} target="_self" rel="opener" className="primary">Đọc trực tuyến</ExternalLink>)
    const link = screen.getByRole('link', { name: 'Đọc trực tuyến' })
    expect(link.getAttribute('href')).toBe(href)
    expect(link.getAttribute('target')).toBe('_blank')
    expect(link.getAttribute('rel')).toBe('noopener noreferrer')
  })

  it('refuses http, javascript, data, protocol-relative, and credential URLs without clickable anchors', () => {
    const unsafeList = [
      'http://lic.ut.edu.vn/book',
      'javascript:alert(1)',
      'data:text/html,hi',
      '//evil.example/book',
      'https://user:pass@evil.example/book',
    ]
    for (const bad of unsafeList) {
      const { container, unmount } = render(
        <ExternalLink href={bad} className="primary compact-action">Tài liệu kiểm thử</ExternalLink>,
      )
      expect(container.querySelector('a')).toBeNull()
      const span = container.querySelector('span')
      expect(span?.textContent).toBe('Tài liệu kiểm thử')
      expect(span?.className || '').not.toContain('primary')
      expect(span?.className || '').not.toContain('compact-action')
      unmount()
    }
  })

  it('supports explicit null fallback to omit dead action buttons cleanly', () => {
    const { container } = render(
      <ExternalLink href="http://insecure.example/doc" className="secondary" fallback={null}>
        Xem thông tin gốc
      </ExternalLink>,
    )
    expect(container.innerHTML).toBe('')
  })
})

describe('SafeMarkdown URL accuracy and XSS hardening', () => {
  it('preserves long https:// URLs with balanced/nested parentheses, queries, fragments, and curly quotes verbatim', () => {
    const wikiUrl = 'https://en.wikipedia.org/wiki/Python_(programming_language)'
    const nestedUrl = 'https://lic.ut.edu.vn/search_(v2_(beta))?q=machine+learning&page=3&lang=vi#result-1'
    const longBare = 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=555&ref=chat&token=' + 'a'.repeat(180) + '#holdings'
    const md = [
      `Xem [Python](${wikiUrl}) và [Tra cứu](${nestedUrl}).`,
      `Đường dẫn đầy đủ: “${longBare}”.`,
    ].join('\n')

    const { container } = render(<SafeMarkdown text={md} />)
    const links = [...container.querySelectorAll('a')]
    expect(links).toHaveLength(3)
    expect(links[0].getAttribute('href')).toBe(wikiUrl)
    expect(links[0].textContent).toBe('Python')
    expect(links[1].getAttribute('href')).toBe(nestedUrl)
    expect(links[1].textContent).toBe('Tra cứu')
    expect(links[2].getAttribute('href')).toBe(longBare)
    expect(links[2].textContent).toBe(longBare)
    for (const a of links) {
      expect(a.getAttribute('target')).toBe('_blank')
      expect(a.getAttribute('rel')).toBe('noopener noreferrer')
    }
    expect(container.textContent).toContain(`“${longBare}”.`)
  })

  it('blocks http:, javascript:, data:, vbscript:, protocol-relative, credential links, nested http->https tricks, and XSS', () => {
    const payload = [
      '[http](http://lic.ut.edu.vn/doc)',
      '[js](javascript:alert(1))',
      '[data](data:text/html,<script>alert(1)</script>)',
      '[vbs](vbscript:msgbox(1))',
      '[proto](//evil.example/a)',
      '[creds](https://admin:secret@evil.example/a)',
      'Bare http: http://insecure.example/page?next=https://lic.ut.edu.vn/safe',
      'Bare HTTP uppercase: HTTP://insecure.example/page?next=https://lic.ut.edu.vn/safe',
      'Bare creds: https://user:pass@evil.example/login',
      '<img src=x onerror=alert(1)><svg onload=alert(2)>',
    ].join('\n')

    const { container } = render(<SafeMarkdown text={payload} />)
    expect(container.querySelectorAll('a')).toHaveLength(0)
    expect(container.querySelector('script, img, svg, iframe')).toBeNull()
    expect(container.textContent).toContain('http://insecure.example/page?next=https://lic.ut.edu.vn/safe')
    expect(container.textContent).toContain('HTTP://insecure.example/page?next=https://lic.ut.edu.vn/safe')
  })

  it('linkifies bare uppercase HTTPS:// URLs safely with normalized https: href', () => {
    const { container } = render(<SafeMarkdown text="Xem thêm tại HTTPS://LIC.UT.EDU.VN/doc" />)
    const links = [...container.querySelectorAll('a')]
    expect(links).toHaveLength(1)
    expect(links[0].getAttribute('href')).toBe('https://lic.ut.edu.vn/doc')
    expect(links[0].textContent).toBe('HTTPS://LIC.UT.EDU.VN/doc')
    expect(links[0].getAttribute('rel')).toBe('noopener noreferrer')
  })

  it('stays linear without ReDoS on pathological repeated markdown link openers', () => {
    const evil = '[a]('.repeat(15000) + 'end'
    const t0 = performance.now()
    const { container } = render(<SafeMarkdown text={evil} />)
    expect(performance.now() - t0).toBeLessThan(300)
    expect(container.querySelector('a')).toBeNull()
    expect(container.textContent).toContain('end')
  })
})

describe('downloadBlob filename sanitization', () => {
  it('normalizes traversal dot segments and control characters to a safe fallback filename', () => {
    const created = []
    const origCreate = document.createElement.bind(document)
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:https://lic.ut.edu.vn/fake-id')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    vi.spyOn(document, 'createElement').mockImplementation(tag => {
      const el = origCreate(tag)
      if (tag === 'a') {
        el.click = vi.fn()
        created.push(el)
      }
      return el
    })

    for (const bad of ['.', '..', '../../..', 'dir/sub/..', 'dir\\.', '\x00..\r\n']) {
      downloadBlob(new Blob(['ok']), bad)
    }
    expect(created.map(el => el.download)).toEqual(['download', 'download', 'download', 'download', 'download', 'download'])
  })
})

describe('formatCitation accuracy and https-only URL enforcement', () => {
  const longHttps = 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=42&tab=marc&lang=vi#section-3'

  it('preserves long https:// URLs verbatim across APA 7, IEEE, RIS, and BibTeX', () => {
    const book = {
      id: 42,
      title: 'Kỹ thuật điều khiển tự động',
      author: 'Nguyễn Văn A; Trần Thị B',
      year: '2025',
      kind: 'digital',
      url: longHttps,
    }
    expect(formatCitation(book, 'apa').text).toContain(longHttps)
    expect(formatCitation(book, 'ieee').text).toContain(longHttps)
    expect(formatCitation(book, 'ris').text).toContain(`UR  - ${longHttps}`)
    expect(formatCitation(book, 'bibtex').text).toContain(`url = {${longHttps}}`)
  })

  it('rejects non-https and credential URLs and falls back to safe source_url when primary url is unsafe', () => {
    const unsafeBook = {
      id: 7,
      title: 'Tài liệu HTTP cũ',
      author: 'Tác giả A',
      year: '2022',
      url: 'http://legacy.ut.edu.vn/book/7',
      source_url: 'https://user:pass@evil.example/book/7',
    }
    for (const style of ['apa', 'ieee', 'ris', 'bibtex']) {
      const { text } = formatCitation(unsafeBook, style)
      expect(text).not.toContain('http://')
      expect(text).not.toContain('user:pass')
      expect(text).not.toContain('UR  -')
      expect(text).not.toContain('url =')
    }

    const fallbackBook = {
      id: 8,
      title: 'Tài liệu có nguồn HTTPS',
      author: 'Tác giả B',
      year: '2024',
      url: 'http://legacy.ut.edu.vn/book/8',
      source_url: longHttps,
    }
    expect(formatCitation(fallbackBook, 'apa').text).toContain(longHttps)
  })

  it('does not fabricate missing title/author/year and strips RIS control-char injection', () => {
    const empty = formatCitation({}, 'ris')
    expect(empty.missingFields).toEqual(['nhan đề', 'tác giả', 'năm xuất bản'])
    expect(empty.text).not.toContain('TI  -')
    expect(empty.text).not.toContain('PY  -')
    expect(empty.text).not.toContain('AU  -')

    const bibEmpty = formatCitation({}, 'bibtex')
    expect(bibEmpty.text).not.toContain('title =')
    expect(bibEmpty.text).not.toContain('author =')
    expect(bibEmpty.text).not.toContain('year =')

    const injected = formatCitation({
      title: 'Sách\r\nUR  - javascript:alert(1)',
      author: 'Tác giả\x00A',
      year: '2024',
    }, 'ris')
    expect(injected.text).not.toContain('\nUR  -')
  })
})

describe('Component empty/error honesty and unsafe link defense', () => {
  it('omits broken anchors in Catalog and BookDetails when book URLs fail safeUrl, while keeping safe source_url fallback', async () => {
    fetch.mockImplementation(async url => {
      if (String(url).includes('/circulation/loans')) {
        return jsonResp({ items: [], total: 0, page: 1, page_size: 50 })
      }
      if (String(url).includes('/catalog?')) {
        return jsonResp({
          source: 'local',
          total: 2,
          page: 1,
          page_size: 20,
          items: [
            { id: 1, title: 'Sách HTTP không an toàn', author: 'A', year: '2023', kind: 'digital', url: 'http://evil.example/1' },
            { id: 2, title: 'Sách có nguồn HTTPS dự phòng', author: 'B', year: '2024', kind: 'digital', url: 'javascript:alert(1)', source_url: 'https://lic.ut.edu.vn/doc/2' },
          ],
        })
      }
      return jsonResp({
        id: 1,
        title: 'Tài liệu số HTTP',
        author: 'A',
        year: '2023',
        kind: 'digital',
        url: 'http://insecure.example/read',
        checked_at: '2026-12-01',
      })
    })

    render(<Catalog circulationEnabled user={{ id: 1, name: 'An' }} />)
    fireEvent.change(screen.getByLabelText('Từ khóa tìm kiếm'), { target: { value: 'sách' } })
    fireEvent.click(screen.getByRole('button', { name: 'Tra cứu', exact: true }))

    await screen.findByText('Sách HTTP không an toàn')
    expect(screen.queryByRole('link', { name: 'Sách HTTP không an toàn' })).toBeNull()
    const safeTitleLink = screen.getByRole('link', { name: 'Sách có nguồn HTTPS dự phòng' })
    expect(safeTitleLink.getAttribute('href')).toBe('https://lic.ut.edu.vn/doc/2')
    expect(screen.getAllByRole('link', { name: /Đọc trực tuyến/ })).toHaveLength(1)
    expect(screen.getAllByRole('link', { name: /Xem thông tin gốc/ })).toHaveLength(1)
    cleanup()

    render(<BookDetails id={1} circulationEnabled onClose={vi.fn()} />)
    await screen.findByText('Tài liệu số HTTP')
    expect(screen.queryByRole('link', { name: /Đọc trực tuyến/ })).toBeNull()
    expect(screen.queryByRole('link', { name: /Xem thông tin tại nguồn/ })).toBeNull()
    expect(screen.getByText('Liên kết đọc trực tuyến chưa khả dụng.')).toBeTruthy()
  })

  it('does not fabricate KPI numbers in Loans when loading fails and guards CirculationActionCard + KnowledgeGapAdmin + bookmarks', async () => {
    fetch.mockRejectedValueOnce(new Error('Không tải được danh sách mượn.'))
    render(<Loans user={{ id: 1, name: 'An' }} circulationEnabled />)
    await screen.findByRole('alert')
    expect(screen.queryByText('Hạn mức tài khoản')).toBeNull()
    expect(screen.queryByText('0 / 5')).toBeNull()
    cleanup()

    render(<CirculationActionCard action={{ type: 'read_online', title: 'Sách số', read_online_url: 'http://insecure.example/pdf' }} user={{ id: 1 }} />)
    expect(screen.queryByRole('link', { name: /Đọc trực tuyến/ })).toBeNull()
    expect(screen.getByText('Liên kết đọc trực tuyến chưa khả dụng.')).toBeTruthy()
    cleanup()

    render(
      <KnowledgeGapAdmin
        rows={null}
        loading={true}
        query={{ kind: 'all', state: 'open', q: '', page: 1 }}
        onQuery={vi.fn()}
      />,
    )
    expect(screen.getByRole('option', { name: 'Chưa xử lý' })).toBeTruthy()
    expect(screen.queryByRole('option', { name: 'Chưa xử lý (0)' })).toBeNull()
    cleanup()

    toggleBookmark({ id: 99, title: 'Sách thử', url: 'http://bad.example/99', source_url: 'https://lic.ut.edu.vn/99' })
    expect(getBookmarks()[0].url).toBe('https://lic.ut.edu.vn/99')
    localStorage.setItem(BOOKMARKS_STORAGE_KEY, JSON.stringify([{ id: 100, title: 'Poisoned', url: 'javascript:alert(1)' }]))
    expect(getBookmarks()[0].url).toBe('')
    clearBookmarks()
  })
})
