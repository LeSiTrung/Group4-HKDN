import { useEffect, useMemo, useState } from 'react'
import { ExternalLink, Icon, Modal } from './UI.jsx'
import { resolveFaqGuideIds } from '../utils/faqGuideIndex.js'

import opacPage3 from '../assets/opac-guide/opac-page-3.webp'
import opacPage4 from '../assets/opac-guide/opac-page-4.webp'
import opacPage6 from '../assets/opac-guide/opac-page-6.webp'
import opacAdvanced from '../assets/faq-guides/opac-advanced.webp'
import opacCallNumber from '../assets/faq-guides/opac-call-number.webp'
import opacMyLoans from '../assets/faq-guides/opac-my-loans.webp'
import opacEbookSelect from '../assets/faq-guides/opac-ebook-select.webp'
import opacAvailability from '../assets/faq-guides/opac-availability.webp'
import opacReserve from '../assets/faq-guides/opac-reserve.webp'
import opacEbookDownload from '../assets/faq-guides/opac-ebook-download.webp'
import dspaceRegister from '../assets/faq-guides/dspace-register.webp'
import dspaceSearch from '../assets/faq-guides/dspace-search.webp'
import dspaceCollections from '../assets/faq-guides/dspace-collections.webp'
import dspaceFulltext from '../assets/faq-guides/dspace-fulltext.webp'
import licCampuses from '../assets/faq-guides/lic-campuses.webp'
import licReadingRoom from '../assets/faq-guides/lic-reading-room.webp'
import licCirculation from '../assets/faq-guides/lic-circulation.webp'
import licComputers from '../assets/faq-guides/lic-computers.webp'
import licHours from '../assets/faq-guides/lic-hours.webp'
import licDatabases from '../assets/faq-guides/lic-databases.webp'
import licProquest from '../assets/faq-guides/lic-proquest.webp'
import licStinet from '../assets/faq-guides/lic-stinet.webp'
import licOpenResources from '../assets/faq-guides/lic-open-resources.webp'
import interlibraryPolicy from '../assets/faq-guides/interlibrary-policy.webp'

const OPAC_V11 = 'https://opacthuvien.ut.edu.vn/opac/Upload/HDSD_TRACUU_OPAC.v1.1.pdf'
const OPAC_2024 = 'https://lic.ut.edu.vn/wp-content/uploads/2024/10/2024.10.16_HD-khai-thac-tai-lieu-tren-OPAC.pdf'
const DSPACE_PDF = 'https://lic.ut.edu.vn/wp-content/uploads/2024/04/2024-Huong-dan-su-dung-Thu-vien-so-DSPACE.pdf'
const LIC_2024 = 'https://lic.ut.edu.vn/wp-content/uploads/2024/11/1.HD-su-dung-thu-vien-va-khai-thac-hieu-qua-cac-CSDL-tai-nguyen-thong-tin-thu-vien.pdf'
const INTERLIBRARY_PDF = 'https://lic.ut.edu.vn/wp-content/uploads/2025/08/2025.07.08_Chinhsachmuonlienthuvien.pdf'

const GUIDE_CATALOG = {
  'opac-p3': {
    src: opacPage3, width: 1237, height: 1600, page: 3, doc: 'Hướng dẫn tra cứu OPAC',
    title: 'Nhập từ khóa và xem kết quả', sourceUrl: `${OPAC_V11}#page=3`,
  },
  'opac-p4': {
    src: opacPage4, width: 1237, height: 1600, page: 4, doc: 'Hướng dẫn tra cứu OPAC',
    title: 'Chọn loại tài liệu', sourceUrl: `${OPAC_V11}#page=4`,
  },
  'opac-p6': {
    src: opacPage6, width: 1237, height: 1600, page: 6, doc: 'Hướng dẫn tra cứu OPAC',
    title: 'Tìm theo nhan đề hoặc tác giả', sourceUrl: `${OPAC_V11}#page=6`,
  },
  'opac-advanced': {
    src: opacAdvanced, width: 909, height: 1261, page: 7, doc: 'Hướng dẫn OPAC 2024',
    title: 'Tìm kiếm nâng cao với toán tử AND / OR / NOT', sourceUrl: `${OPAC_2024}#page=7`,
  },
  'opac-call-number': {
    src: opacCallNumber, width: 884, height: 1262, page: 8, doc: 'Hướng dẫn OPAC 2024',
    title: 'Ý nghĩa ký hiệu kho xếp giá (KS1V, KS2V, KS3V)', sourceUrl: `${OPAC_2024}#page=8`,
  },
  'opac-my-loans': {
    src: opacMyLoans, width: 907, height: 1261, page: 10, doc: 'Hướng dẫn OPAC 2024',
    title: 'Xem sách đang mượn trong Trang cá nhân OPAC', sourceUrl: `${OPAC_2024}#page=10`,
  },
  'opac-ebook-select': {
    src: opacEbookSelect, width: 884, height: 1260, page: 11, doc: 'Hướng dẫn OPAC 2024',
    title: 'Chọn mục Tài liệu số (Toàn văn) trên OPAC', sourceUrl: `${OPAC_2024}#page=11`,
  },
  'opac-availability': {
    src: opacAvailability, width: 1400, height: 788, page: 19, doc: 'Tài liệu hướng dẫn LIC UTH',
    title: 'Xem tình trạng tài liệu RỖI hay BẬN trên OPAC', sourceUrl: `${LIC_2024}#page=19`,
  },
  'opac-reserve': {
    src: opacReserve, width: 1400, height: 788, page: 20, doc: 'Tài liệu hướng dẫn LIC UTH',
    title: 'Đăng ký mượn sách đang rỗi trên OPAC', sourceUrl: `${LIC_2024}#page=20`,
  },
  'opac-ebook-download': {
    src: opacEbookDownload, width: 1400, height: 788, page: 22, doc: 'Tài liệu hướng dẫn LIC UTH',
    title: 'Xem và tải toàn văn tài liệu số trên OPAC', sourceUrl: `${LIC_2024}#page=22`,
  },
  'dspace-register': {
    src: dspaceRegister, width: 916, height: 976, page: 2, doc: 'Hướng dẫn Thư viện số DSpace',
    title: 'Đăng ký tài khoản và đăng nhập DSpace UTH', sourceUrl: `${DSPACE_PDF}#page=2`,
  },
  'dspace-search': {
    src: dspaceSearch, width: 916, height: 1171, page: 3, doc: 'Hướng dẫn Thư viện số DSpace',
    title: 'Tìm kiếm tài liệu trên Thư viện số DSpace', sourceUrl: `${DSPACE_PDF}#page=3`,
  },
  'dspace-collections': {
    src: dspaceCollections, width: 948, height: 768, page: 5, doc: 'Hướng dẫn Thư viện số DSpace',
    title: 'Chọn tài liệu theo bộ sưu tập & đơn vị', sourceUrl: `${DSPACE_PDF}#page=5`,
  },
  'dspace-fulltext': {
    src: dspaceFulltext, width: 901, height: 1171, page: 7, doc: 'Hướng dẫn Thư viện số DSpace',
    title: 'Đăng nhập để mở toàn văn tài liệu DSpace', sourceUrl: `${DSPACE_PDF}#page=7`,
  },
  'lic-campuses': {
    src: licCampuses, width: 1400, height: 788, page: 4, doc: 'Giới thiệu Thư viện UTH',
    title: 'Tổng quan 3 cơ sở Trung tâm Thông tin – Thư viện', sourceUrl: `${LIC_2024}#page=4`,
  },
  'lic-reading-room': {
    src: licReadingRoom, width: 1400, height: 788, page: 6, doc: 'Giới thiệu Thư viện UTH',
    title: 'Không gian phòng đọc, học tập và nghiên cứu', sourceUrl: `${LIC_2024}#page=6`,
  },
  'lic-circulation': {
    src: licCirculation, width: 1400, height: 788, page: 7, doc: 'Giới thiệu Thư viện UTH',
    title: 'Quầy phục vụ mượn – trả tài liệu tại thư viện', sourceUrl: `${LIC_2024}#page=7`,
  },
  'lic-computers': {
    src: licComputers, width: 1400, height: 788, page: 8, doc: 'Giới thiệu Thư viện UTH',
    title: 'Phòng máy tính và Internet phục vụ tra cứu', sourceUrl: `${LIC_2024}#page=8`,
  },
  'lic-hours': {
    src: licHours, width: 1400, height: 788, page: 12, doc: 'Giới thiệu Thư viện UTH',
    title: 'Lịch thời gian phục vụ tham khảo của LIC UTH', sourceUrl: `${LIC_2024}#page=12`,
  },
  'lic-databases': {
    src: licDatabases, width: 1400, height: 788, page: 16, doc: 'Tài liệu hướng dẫn LIC UTH',
    title: 'Danh mục cơ sở dữ liệu điện tử tại LIC UTH', sourceUrl: `${LIC_2024}#page=16`,
  },
  'lic-proquest': {
    src: licProquest, width: 1400, height: 788, page: 24, doc: 'Tài liệu hướng dẫn LIC UTH',
    title: 'Truy cập CSDL ProQuest Central qua mạng nội bộ UTH', sourceUrl: `${LIC_2024}#page=24`,
  },
  'lic-stinet': {
    src: licStinet, width: 1400, height: 788, page: 30, doc: 'Tài liệu hướng dẫn LIC UTH',
    title: 'Mạng liên kết nguồn lực KH-CN TP.HCM (STINET)', sourceUrl: `${LIC_2024}#page=30`,
  },
  'lic-open-resources': {
    src: licOpenResources, width: 1400, height: 788, page: 32, doc: 'Tài liệu hướng dẫn LIC UTH',
    title: 'Nguồn học liệu mở và CSDL KH-CN truy cập tự do', sourceUrl: `${LIC_2024}#page=32`,
  },
  'interlibrary-policy': {
    src: interlibraryPolicy, width: 918, height: 1203, page: 1, doc: 'Chính sách mượn liên thư viện',
    title: 'Quy định mượn liên thư viện UTH – ĐH Bách khoa', sourceUrl: `${INTERLIBRARY_PDF}#page=1`,
  },
}

export default function GuideImage({ sourceUrl, sources, answerText = '' }) {
  const [activeIndex, setActiveIndex] = useState(null)
  const [failedIds, setFailedIds] = useState(() => new Set())

  const items = useMemo(() => {
    const input = sources ?? (sourceUrl ? [sourceUrl] : [])
    const ids = resolveFaqGuideIds(input, answerText, { max: 3 })
    return ids
      .filter(id => Object.hasOwn(GUIDE_CATALOG, id))
      .map(id => ({ id, ...GUIDE_CATALOG[id] }))
  }, [sourceUrl, sources, answerText])

  const multi = items.length > 1
  const current = activeIndex != null && items[activeIndex] ? items[activeIndex] : null

  useEffect(() => {
    if (activeIndex == null || !multi) return undefined
    const onKeyDown = (event) => {
      if (event.key === 'ArrowRight') {
        event.preventDefault()
        setActiveIndex(i => (i == null ? null : (i + 1) % items.length))
      } else if (event.key === 'ArrowLeft') {
        event.preventDefault()
        setActiveIndex(i => (i == null ? null : (i - 1 + items.length) % items.length))
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [activeIndex, multi, items.length])

  if (!items.length) return null

  const markFailed = (id) => {
    setFailedIds(prev => {
      if (prev.has(id)) return prev
      const next = new Set(prev)
      next.add(id)
      return next
    })
  }

  return (
    <section className="guide-section" aria-label="Hình ảnh minh họa hướng dẫn">
      <div className="guide-section-head">
        <span className="guide-section-label">
          <Icon name="file" size={14} />
          Minh họa từ tài liệu hướng dẫn LIC UTH
        </span>
        {multi && <span className="guide-section-count">{items.length} hình</span>}
      </div>
      <div className={`guide-gallery ${multi ? 'guide-gallery--multi' : 'guide-gallery--single'}`}>
        {items.map((image, index) => {
          const isFailed = failedIds.has(image.id)
          if (isFailed) {
            return (
              <p className="guide-note" key={image.id}>
                Không tải được ảnh minh họa ({image.title}). Bạn vẫn có thể mở trực tiếp{' '}
                <ExternalLink href={image.sourceUrl}>Xem trang {image.page} trong PDF gốc</ExternalLink>.
              </p>
            )
          }
          return (
            <figure className="guide-image" key={image.id}>
              <button
                type="button"
                className="guide-preview"
                aria-label={`Phóng to hình: ${image.title}`}
                onClick={() => setActiveIndex(index)}
              >
                <div className="guide-preview-stage">
                  <img
                    src={image.src}
                    alt={`${image.doc}: ${image.title} (trang ${image.page})`}
                    width={image.width}
                    height={image.height}
                    loading="lazy"
                    decoding="async"
                    onError={() => markFailed(image.id)}
                  />
                </div>
                <span><Icon name="search" size={15} /> Phóng to hình hướng dẫn</span>
              </button>
              <figcaption>
                <div className="guide-caption-head">
                  {multi && <span className="guide-step-pill">Hình {index + 1}/{items.length}</span>}
                  <strong>{image.title} · Trang {image.page}</strong>
                </div>
                <p className="guide-note">{image.doc} · Giao diện và số liệu trong ảnh là minh họa từ tài liệu hướng dẫn; có thể khác hiện tại.</p>
                <ExternalLink href={image.sourceUrl}>Xem trang {image.page} trong PDF gốc</ExternalLink>
              </figcaption>
            </figure>
          )
        })}
      </div>
      {current && (
        <Modal
          title={`Hình hướng dẫn - ${current.title} · Trang ${current.page}${multi ? ` (${activeIndex + 1}/${items.length})` : ''}`}
          onClose={() => setActiveIndex(null)}
        >
          <div className="guide-modal-stage">
            <img
              className="guide-full-image"
              src={current.src}
              alt={`${current.doc}: ${current.title} (trang ${current.page})`}
              width={current.width}
              height={current.height}
              decoding="async"
              onError={() => markFailed(current.id)}
            />
          </div>
          <div className="guide-modal-actions">
            {multi && (
              <div className="guide-modal-nav">
                <button
                  type="button"
                  className="secondary compact-action"
                  onClick={() => setActiveIndex(i => (i - 1 + items.length) % items.length)}
                >
                  ← Hình trước
                </button>
                <span className="subtle">{activeIndex + 1} / {items.length}</span>
                <button
                  type="button"
                  className="secondary compact-action"
                  onClick={() => setActiveIndex(i => (i + 1) % items.length)}
                >
                  Hình sau →
                </button>
              </div>
            )}
            <div className="inline-actions">
              <a href={current.src} target="_blank" rel="noopener noreferrer">Mở ảnh kích thước gốc</a>
              <ExternalLink href={current.sourceUrl}>Xem trang {current.page} trong PDF gốc</ExternalLink>
            </div>
          </div>
        </Modal>
      )}
    </section>
  )
}
