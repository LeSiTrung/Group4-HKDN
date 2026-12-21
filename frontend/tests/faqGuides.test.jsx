// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { countFaqGuidesForKnowledge, hasFaqGuides, resolveFaqGuideIds } from '../src/utils/faqGuideIndex.js'
import GuideImage from '../src/components/GuideImage.jsx'
import ChatMessage from '../src/components/ChatMessage.jsx'

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; this.querySelector('button')?.focus() }
  HTMLDialogElement.prototype.close = function () { this.open = false }
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('FAQ visual guide index & gallery', () => {
  it('resolves official guide images across OPAC, DSpace, LIC facilities, databases, and interlibrary loan', () => {
    expect(resolveFaqGuideIds([{ url: 'https://opacthuvien.ut.edu.vn/opac/Upload/HDSD_TRACUU_OPAC.v1.1.pdf#page=7' }]))
      .toEqual(['opac-reserve'])
    expect(resolveFaqGuideIds([{ url: 'https://opacthuvien.ut.edu.vn/opac/Upload/HDSD_TRACUU_OPAC.v1.1.pdf#page=12' }]))
      .toEqual(['opac-my-loans'])
    expect(resolveFaqGuideIds([{ url: 'https://opacthuvien.ut.edu.vn/opac/OSearchAdvanced.aspx' }]))
      .toEqual(['opac-advanced'])
    expect(resolveFaqGuideIds([{ url: 'https://lic.ut.edu.vn/wp-content/uploads/2024/04/2024-Huong-dan-su-dung-Thu-vien-so-DSPACE.pdf#page=3' }]))
      .toEqual(['dspace-search', 'dspace-collections'])
    expect(resolveFaqGuideIds([{ url: 'https://lic.ut.edu.vn/wp-content/uploads/2024/04/2024-Huong-dan-su-dung-Thu-vien-so-DSPACE.pdf#page=7' }]))
      .toEqual(['dspace-fulltext'])
    expect(resolveFaqGuideIds([{ url: 'https://lic.ut.edu.vn/wp-content/uploads/2025/08/2025.07.08_Chinhsachmuonlienthuvien.pdf' }]))
      .toEqual(['interlibrary-policy'])
    expect(resolveFaqGuideIds([{ url: 'https://lic.ut.edu.vn/dich-vu-thu-vien/phuc-vu-phong-doc/' }]))
      .toEqual(['lic-reading-room'])
    expect(resolveFaqGuideIds([{ url: 'https://lic.ut.edu.vn/wp-content/uploads/2024/11/1.HD-su-dung-thu-vien-va-khai-thac-hieu-qua-cac-CSDL-tai-nguyen-thong-tin-thu-vien.pdf#page=12' }]))
      .toEqual(['lic-hours'])
  })

  it('disambiguates shared OPAC root URL by FAQ title or answer context', () => {
    expect(resolveFaqGuideIds(
      [{ url: 'https://opacthuvien.ut.edu.vn/opac/', title: 'Tìm tài liệu số và tải ebook thế nào?' }],
    )).toEqual(['opac-ebook-select', 'opac-ebook-download'])

    expect(resolveFaqGuideIds(
      [{ url: 'https://opacthuvien.ut.edu.vn/opac/', title: 'Xem sách còn bản rỗi và ký hiệu xếp giá ở đâu?' }],
    )).toEqual(['opac-availability', 'opac-call-number'])

    expect(resolveFaqGuideIds(
      [{ url: 'https://opacthuvien.ut.edu.vn/opac/', title: 'OPAC không có kết quả thì làm sao?' }],
    )).toEqual(['opac-p3', 'opac-advanced'])
  })

  it('does not attach images to pure text policy URLs without official visual guides', () => {
    expect(hasFaqGuides([{ url: 'https://lic.ut.edu.vn/noi-quy-thu-vien/' }])).toBe(false)
    expect(hasFaqGuides([{ url: 'https://lic.ut.edu.vn/dich-vu-thu-vien/ho-tro-nhanh/' }])).toBe(false)
    expect(countFaqGuidesForKnowledge({
      title: 'Tìm tài liệu trong bộ sưu tập DSpace',
      source_url: 'https://lic.ut.edu.vn/wp-content/uploads/2024/04/2024-Huong-dan-su-dung-Thu-vien-so-DSPACE.pdf#page=3',
    })).toBe(2)
  })

  it('renders a multi-step gallery with zoom lightbox navigation and keyboard arrows', () => {
    render(
      <GuideImage
        sources={[{ url: 'https://lic.ut.edu.vn/wp-content/uploads/2024/04/2024-Huong-dan-su-dung-Thu-vien-so-DSPACE.pdf#page=3' }]}
      />,
    )

    expect(screen.getByText('Minh họa từ tài liệu hướng dẫn LIC UTH')).toBeTruthy()
    expect(screen.getByText('2 hình')).toBeTruthy()
    expect(screen.getByText('Hình 1/2')).toBeTruthy()
    expect(screen.getByText('Hình 2/2')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: /Tìm kiếm tài liệu trên Thư viện số DSpace/i }))
    expect(screen.getByText('1 / 2')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: /Hình sau/i }))
    expect(screen.getByText('2 / 2')).toBeTruthy()

    fireEvent.keyDown(window, { key: 'ArrowLeft' })
    expect(screen.getByText('1 / 2')).toBeTruthy()
  })

  it('shows visual guides in ChatMessage for answered reviewed FAQs and withholds on needs_confirmation or not_found', () => {
    const { rerender } = render(
      <ChatMessage
        item={{
          id: 1,
          role: 'assistant',
          mode: 'faq',
          status: 'answered',
          content: 'Để tìm kiếm nâng cao trên OPAC, chọn toán tử AND, OR hoặc NOT.',
          sources: [{
            title: 'Dùng tìm kiếm nâng cao AND OR NOT thế nào?',
            url: 'https://opacthuvien.ut.edu.vn/opac/OSearchAdvanced.aspx',
          }],
        }}
        bookmarks={[]}
      />,
    )
    expect(screen.getByRole('img', { name: /Tìm kiếm nâng cao với toán tử AND \/ OR \/ NOT/i })).toBeTruthy()

    rerender(
      <ChatMessage
        item={{
          id: 2,
          role: 'assistant',
          mode: 'faq',
          status: 'needs_confirmation',
          content: 'Chính sách mượn liên thư viện cần xác nhận thêm với LIC.',
          sources: [{
            title: 'Chính sách mượn liên thư viện UTH và Đại học Bách khoa',
            url: 'https://lic.ut.edu.vn/wp-content/uploads/2025/08/2025.07.08_Chinhsachmuonlienthuvien.pdf',
          }],
        }}
        bookmarks={[]}
      />,
    )
    expect(screen.queryByRole('img')).toBeNull()

    rerender(
      <ChatMessage
        item={{
          id: 3,
          role: 'assistant',
          mode: 'faq',
          status: 'not_found',
          content: 'Không tìm thấy thông tin phù hợp.',
          sources: [{
            title: 'Tìm kiếm nâng cao',
            url: 'https://opacthuvien.ut.edu.vn/opac/OSearchAdvanced.aspx',
          }],
        }}
        bookmarks={[]}
      />,
    )
    expect(screen.queryByRole('img')).toBeNull()
  })
})
