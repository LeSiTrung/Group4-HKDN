import { useEffect, useId, useState } from 'react'
import '../admin.css'
import { Icon, Modal } from './UI.jsx'
import { foldSearch } from '../utils/text.js'

const keywords = {
  books: 'sách tồn kho OCR tải tệp nhập liệu', knowledge: 'FAQ hỏi đáp quy định',
  users: 'bạn đọc phân quyền thủ thư', circulation: 'quá hạn đặt chỗ phiếu',
  status: 'dashboard thống kê hiệu năng sao lưu RAG AI', schedules: 'giờ mở cửa',
  gaps: 'câu hỏi thiếu nguồn', jobs: 'crawl', audit: 'lịch sử thao tác CSV',
}

export default function AdminFinder({ groups, navigate, preload }) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const id = useId()
  function show() {
    setQuery('')
    setActive(0)
    setOpen(true)
  }
  useEffect(() => {
    function shortcut(e) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && !document.querySelector('dialog[open], [role="dialog"]')) {
        e.preventDefault()
        show()
      }
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [])
  const terms = foldSearch(query).split(/\s+/)
  const items = groups.flatMap(group => group.items).filter(item => {
    const value = foldSearch(item.title + ' ' + (keywords[item.id] || ''))
    return terms.every(term => value.includes(term))
  })
  function choose(item) {
    setOpen(false)
    navigate(item.id)
  }
  function move(e) {
    if (!items.length || e.nativeEvent.isComposing) return
    if (e.key === 'Enter' && items[active]) {
      e.preventDefault()
      choose(items[active])
    } else if (['ArrowDown', 'ArrowUp'].includes(e.key)) {
      e.preventDefault()
      const next = (active + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length
      setActive(next)
      document.getElementById(id + next)?.scrollIntoView?.({ block: 'nearest' })
    }
  }
  return <>
    <button className="admin-find" aria-label="Tìm phân hệ" aria-keyshortcuts="Control+k Meta+k" onClick={show}>
      <Icon name="search" size={17} /><span>Tìm phân hệ</span><kbd>Ctrl K</kbd>
    </button>
    {open && <Modal title="Tìm phân hệ" className="admin-finder" onClose={() => setOpen(false)}>
      <input data-autofocus="" role="combobox" aria-label="Tên hoặc nghiệp vụ" aria-expanded="true"
        aria-controls={id} aria-autocomplete="list" aria-activedescendant={items[active] ? id + active : undefined}
        placeholder="Tìm theo tên, OCR, quá hạn, phân quyền…" value={query}
        onChange={e => { setQuery(e.target.value); setActive(0) }} onKeyDown={move} />
      <div role="listbox" id={id} aria-label="Phân hệ">
        {items.map((item, i) => <div key={item.id} id={id + i} role="option" aria-selected={i === active}
          onMouseEnter={() => preload(item.id)} onClick={() => choose(item)}>
          <Icon name={item.icon} size={18} />{item.title}<Icon name="arrow" size={16} />
        </div>)}
      </div>
      {!items.length && <p role="status">Không có phân hệ phù hợp. Hãy thử từ khóa khác.</p>}
    </Modal>}
  </>
}
