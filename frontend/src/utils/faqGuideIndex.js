const OPAC_V11_PDF = 'https://opacthuvien.ut.edu.vn/opac/Upload/HDSD_TRACUU_OPAC.v1.1.pdf'
const DSPACE_PDF = 'https://lic.ut.edu.vn/wp-content/uploads/2024/04/2024-Huong-dan-su-dung-Thu-vien-so-DSPACE.pdf'
const LIC_GUIDE_2022 = 'https://lic.ut.edu.vn/wp-content/uploads/2022/10/1.-HD-su-dung-thu-vien-va-khai-thac-hieu-qua-cac-CSDL-tai-nguyen-thong-tin-thu-vien.pdf'
const LIC_GUIDE_2024 = 'https://lic.ut.edu.vn/wp-content/uploads/2024/11/1.HD-su-dung-thu-vien-va-khai-thac-hieu-qua-cac-CSDL-tai-nguyen-thong-tin-thu-vien.pdf'
const INTERLIBRARY_PDF = 'https://lic.ut.edu.vn/wp-content/uploads/2025/08/2025.07.08_Chinhsachmuonlienthuvien.pdf'

const EXACT_URL_MAP = {
  [`${OPAC_V11_PDF}#page=3`]: ['opac-p3'],
  [`${OPAC_V11_PDF}#page=4`]: ['opac-p4'],
  [`${OPAC_V11_PDF}#page=6`]: ['opac-p6'],
  [`${OPAC_V11_PDF}#page=7`]: ['opac-reserve'],
  [`${OPAC_V11_PDF}#page=12`]: ['opac-my-loans'],
  'https://opacthuvien.ut.edu.vn/opac/OSearchAdvanced.aspx': ['opac-advanced'],
  [`${DSPACE_PDF}#page=1`]: ['dspace-register'],
  [`${DSPACE_PDF}#page=3`]: ['dspace-search', 'dspace-collections'],
  [`${DSPACE_PDF}#page=7`]: ['dspace-fulltext'],
  'https://thuvienso.ut.edu.vn/home': ['dspace-search', 'dspace-collections'],
  [`${LIC_GUIDE_2022}#page=12`]: ['lic-hours'],
  [`${LIC_GUIDE_2024}#page=12`]: ['lic-hours'],
  'https://lic.ut.edu.vn/': ['lic-campuses'],
  'https://lic.ut.edu.vn/dich-vu-thu-vien/phuc-vu-phong-doc/': ['lic-reading-room'],
  'https://lic.ut.edu.vn/dich-vu-thu-vien/hoc-tap-ca-nhan-hoc-nhom/': ['lic-reading-room'],
  'https://lic.ut.edu.vn/dich-vu-thu-vien/phuc-vu-muon-tra-tai-lieu/': ['lic-circulation'],
  'https://lic.ut.edu.vn/dich-vu-thu-vien/su-dung-may-tinh-internet/': ['lic-computers'],
  'https://lic.ut.edu.vn/thong-tin-cac-tai-lieu-co-ban-quyen-da-duoc-xay-dung-va-trien-khai-tren-cac-he-thong-cua-nha-truong/': ['lic-databases', 'lic-stinet'],
  'https://lic.ut.edu.vn/dich-vu-thu-vien/huong-dan-su-dung-tai-nguyen-thu-vien/': ['lic-databases'],
  'https://lic.ut.edu.vn/thong-bao-ve-viec-khai-thac-cac-co-so-du-lieu/': ['lic-proquest'],
  'https://lic.ut.edu.vn/tai-nguyen-thong-tin-thu-vien/nguon-tai-nguyen-mo/': ['lic-open-resources', 'lic-stinet'],
  [INTERLIBRARY_PDF]: ['interlibrary-policy'],
  'https://lic.ut.edu.vn/v-v-trien-khai-dich-vu-muon-lien-thu-vien-giua-trung-tam-thong-tin-thu-vien-truong-dh-giao-thong-van-tai-tp-hcm-va-thu-vien-truong-dh-bach-khoa-dhqg-hcm/': ['interlibrary-policy'],
}

function normalizeHint(text) {
  return String(text || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'd')
    .toLowerCase()
}

function matchSharedOpacRoot(hintText) {
  const hint = normalizeHint(hintText)
  if (/(ebook|tai lieu so|tai file|download|toan van)/.test(hint)) {
    return ['opac-ebook-select', 'opac-ebook-download']
  }
  if (/(ban roi|xep gia|ky hieu|tinh trang|con sach|ks1v|ks2v|ks3v)/.test(hint)) {
    return ['opac-availability', 'opac-call-number']
  }
  if (/(khong co ket qua|khong tim thay|mo rong tu khoa)/.test(hint)) {
    return ['opac-p3', 'opac-advanced']
  }
  return ['opac-p3']
}

export function resolveFaqGuideIds(sources, answerText = '', { max = 3 } = {}) {
  const list = Array.isArray(sources) ? sources : sources ? [sources] : []
  const ids = []
  const seen = new Set()
  const push = (id) => {
    if (!id || seen.has(id) || ids.length >= max) return
    seen.add(id)
    ids.push(id)
  }

  for (const item of list) {
    const url = typeof item === 'string' ? item.trim() : String(item?.url || item?.source_url || '').trim()
    if (!url) continue
    if (Object.hasOwn(EXACT_URL_MAP, url)) {
      for (const id of EXACT_URL_MAP[url]) push(id)
      continue
    }
    if (url === 'https://opacthuvien.ut.edu.vn/opac/' || url === 'https://opacthuvien.ut.edu.vn/opac') {
      const title = typeof item === 'object' ? `${item.title || ''} ${item.question || ''}` : ''
      for (const id of matchSharedOpacRoot(`${title} ${answerText}`)) push(id)
    }
  }
  return ids
}

export function hasFaqGuides(sources, answerText = '') {
  return resolveFaqGuideIds(sources, answerText, { max: 1 }).length > 0
}

export function countFaqGuidesForKnowledge(row) {
  if (!row?.source_url) return 0
  return resolveFaqGuideIds(
    [{ url: row.source_url, title: row.title, question: row.question }],
    row.answer || '',
    { max: 3 },
  ).length
}
