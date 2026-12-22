import { Suspense, useEffect, useRef, useState } from 'react'
import { api } from '../services/chatApi.js'
import { CITATION_STYLES, formatCitation } from '../utils/citations.js'
import { downloadBlob } from '../utils/download.js'
import { getBookmarks, subscribeBookmarks } from '../utils/bookmarks.js'
import { displayDate, ErrorNotice, Icon } from './UI.jsx'
import { PrivateStudy } from '@views'
import './study.css'

const sections = ['Tổng quan', 'Tủ sách', 'Nghiên cứu', 'Đọc tệp riêng']
const groups = ['Muốn đọc', 'Đang đọc', 'Đã đọc', 'Ôn thi', 'Đồ án']
function ShelfEntry({ book, save, busy }) {
  const [confirmRemove, setConfirmRemove] = useState(false)
  return (
    <article className="study-entry">
      <h3>{book.title}</h3>
      <span>
        {[book.author, book.year].filter(Boolean).join(' · ')}
      </span>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          save(book.id, Object.fromEntries(new FormData(e.currentTarget)))
        }}
      >
        <label>
          Bộ sưu tập
          <input
            name="collection"
            list="study-groups"
            required
            maxLength={60}
            defaultValue={book.collection}
          />
        </label>
        <label>
          Ghi chú
          <textarea name="note" maxLength={1000} defaultValue={book.note} />
        </label>
        <div className="inline-actions">
          <button disabled={busy} className="secondary">
            Lưu thay đổi
          </button>
          {!confirmRemove ? (
            <button type="button" className="text-button destructive-text" disabled={busy} onClick={() => setConfirmRemove(true)}>
              Bỏ khỏi tủ
            </button>
          ) : (
            <span className="inline-actions" role="alert">
              <small>Bỏ tài liệu này khỏi tủ?</small>
              <button type="button" className="secondary compact-action" disabled={busy} onClick={() => setConfirmRemove(false)}>Hủy</button>
              <button type="button" className="danger compact-action" disabled={busy} onClick={() => { setConfirmRemove(false); save(book.id) }}>Xác nhận bỏ</button>
            </span>
          )}
        </div>
      </form>
    </article>
  )
}

const readBookParam = () => new URLSearchParams(location.hash.split('?')[1]).get('book')

export default function Study({ user, circulation, login, history, resume }) {
  const [bookParam, setBookParam] = useState(readBookParam)
  const [candidate, setCandidate] = useState(null)
  const [section, setSection] = useState(bookParam ? 1 : 0)
  const [privateStudyVisited, setPrivateStudyVisited] = useState(false)
  const [shelf, setShelf] = useState(null)
  const [filter, setFilter] = useState('')
  const [style, setStyle] = useState('apa')
  const [term, setTerm] = useState('')
  const [books, setBooks] = useState(null)
  const [busyCount, setBusyCount] = useState(0)
  const busy = busyCount > 0
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [updates, setUpdates] = useState(null)
  const [field, setField] = useState('')
  const [suggested, setSuggested] = useState(null)
  const [contrast, setContrast] = useState(false)
  const [verifyMail, setVerifyMail] = useState(false)
  const [code, setCode] = useState('')
  const mail = (action) =>
    run('mail', async (signal, isCurrent) => {
      const { enabled } = await api('/study-mail', { method: 'PUT', body: { action, code }, signal })
      if (!isCurrent()) return
      setVerifyMail(action === 'request')
      setCode('')
      setUpdates((prev) => ({ ...prev, mail_enabled: enabled }))
      setNotice(
        action === 'disable'
          ? 'Đã tắt bản tin email.'
          : action === 'request'
            ? 'Đã gửi mã xác nhận 6 chữ số tới email của bạn.'
            : 'Đã bật bản tin email theo chủ đề.',
      )
    })
  const [topic, setTopic] = useState('')
  const [summary, setSummary] = useState(null)
  const [prompt, setPrompt] = useState('')
  const [font, setFont] = useState(16)
  const [local, setLocal] = useState(getBookmarks)
  const runSeqs = useRef({})
  const runAborts = useRef({})
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      for (const controller of Object.values(runAborts.current)) controller?.abort()
      runAborts.current = {}
    }
  }, [])
  useEffect(() => {
    const onHashChange = () => {
      const next = readBookParam()
      setBookParam(next)
      if (next) setSection(1)
    }
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])
  useEffect(() => subscribeBookmarks(() => setLocal(getBookmarks())), [])
  useEffect(() => {
    if (!user) return
    const controller = new AbortController()
    const load = (path, setter) =>
      api(path, { signal: controller.signal })
        .then((data) => {
          if (!controller.signal.aborted) setter(data)
        })
        .catch((err) => {
          if (!controller.signal.aborted) setError(err.message)
        })
    if (/^[1-9]\d*$/.test(bookParam)) load('/catalog/' + bookParam, setCandidate)
    else setCandidate(null)
    load('/shelf', setShelf)
    load('/study-updates', setUpdates)
    if (circulation) load('/circulation/loans?status=active&page_size=50', (data) => setSummary(data.summary))
    return () => controller.abort()
  }, [user, circulation, bookParam])
  async function run(channel, action) {
    const seq = (runSeqs.current[channel] || 0) + 1
    runSeqs.current[channel] = seq
    runAborts.current[channel]?.abort()
    const controller = new AbortController()
    runAborts.current[channel] = controller
    setBusyCount(c => c + 1)
    setError('')
    setNotice('')
    const isCurrent = () => mounted.current && runSeqs.current[channel] === seq && !controller.signal.aborted
    try {
      await action(controller.signal, isCurrent)
    } catch (e) {
      if (isCurrent() && !e.aborted) setError(e.message)
    } finally {
      if (runAborts.current[channel] === controller) delete runAborts.current[channel]
      if (mounted.current) setBusyCount(c => Math.max(0, c - 1))
    }
  }
  const follow = (nextTopic, shouldFollow) =>
    run('topic', async (signal, isCurrent) => {
      await api('/topics', { method: 'PUT', body: { topic: nextTopic, follow: shouldFollow }, signal })
      if (!isCurrent()) return
      setSuggested(null)
      setTopic('')
      const next = await api('/study-updates', { signal })
      if (isCurrent()) {
        setUpdates(next)
        setNotice(shouldFollow ? `Đã theo dõi chủ đề “${nextTopic}”.` : `Đã bỏ theo dõi chủ đề “${nextTopic}”.`)
      }
    })
  const save = (id, body) =>
    run(`shelf:${id}`, async (signal, isCurrent) => {
      const data = await api('/shelf/' + id, { method: body ? 'PUT' : 'DELETE', body, signal })
      if (!isCurrent()) return
      setShelf(data)
      setSuggested((prev) => prev && prev.filter((item) => !data.some((saved) => saved.id === item.id)))
      if (!data.some((b) => b.collection === filter)) setFilter('')
      setNotice(body ? 'Đã lưu thay đổi vào tủ sách.' : 'Đã bỏ tài liệu khỏi tủ sách.')
    })
  const add = (book) => (!user ? login() : save(book.id, { collection: groups[0], note: '' }))
  const entries = shelf || []
  const options = [...new Set([...groups, ...entries.map((b) => b.collection)])]
  const shown = entries.filter((b) => !filter || b.collection === filter)
  const citations = shown.map((book) => formatCitation(book, style))
  function exportShelf() {
    const ext = { bibtex: 'bib', ris: 'ris' }[style] || 'txt'
    downloadBlob(
      new Blob([citations.map((c) => c.text).join('\r\n\r\n') + '\r\n'], {
        type: 'text/plain;charset=utf-8',
      }),
      'thu-vien-uth.' + ext,
    )
  }
  function list(items) {
    return items.map((b) => (
      <article className="study-row" key={b.id}>
        <div>
          <strong>{b.title}</strong>
          {b.reason && (
            <p>
              Khớp ngành · {b.reason}
              {b.topic && ' · Có chủ đề đang theo dõi'}
            </p>
          )}
          <p>{[b.author, b.year].filter(Boolean).join(' · ')}</p>
        </div>
        {entries.some((x) => x.id === b.id) ? (
          <span>Đã lưu</span>
        ) : (
          <button className="secondary" disabled={busy || (user && !shelf)} onClick={() => add(b)}>
            Thêm vào tủ
          </button>
        )}
      </article>
    ))
  }
  return (
    <div className={'content-page study' + (contrast ? ' study-contrast' : '')} style={{ fontSize: font }}>
      <div className="page-heading">
        <span className="eyebrow">KHÔNG GIAN HỌC TẬP</span>
        <h1>{user ? 'Chào ' + user.name : 'Góc học tập'}</h1>
        <p>Tìm nguồn, lưu tài liệu theo chủ đề và ôn tập ngay trên thiết bị.</p>
      </div>
      <div className="study-sections">
        <div className="inline-actions study-section-nav" role="group" aria-label="Mục trong Góc học tập">
          {sections.map((s, i) => (
            <button
              key={s}
              type="button"
              className={section === i ? 'primary' : 'secondary'}
              aria-pressed={section === i}
              onMouseEnter={i === 3 ? () => { void PrivateStudy.preload() } : undefined}
              onFocus={i === 3 ? () => { void PrivateStudy.preload() } : undefined}
              onClick={() => {
                if (i === 3) setPrivateStudyVisited(true)
                setSection(i)
                setError('')
              }}
            >
              {s}
            </button>
          ))}
        </div>
        <div className="inline-actions study-display-controls" role="group" aria-label="Tùy chỉnh hiển thị">
          <button
            type="button"
            className="text-button"
            aria-pressed={font === 19}
            onClick={() => setFont(font === 16 ? 19 : 16)}
          >
            Chữ lớn
          </button>
          <button type="button" className="text-button" aria-pressed={contrast} onClick={() => setContrast(!contrast)}>
            Tương phản cao
          </button>
        </div>
      </div>
      <ErrorNotice>{error}</ErrorNotice>
      {notice && (
        <div className="notice success-notice" role="status">
          <Icon name="check" />
          <span>{notice}</span>
        </div>
      )}
      {!user && section < 2 && (
        <button className="secondary" onClick={login}>
          Đăng nhập để lưu tủ sách
        </button>
      )}
      {section === 0 && (
        <>
          <div className="study-stats">
            {[
              ['Đã lưu', shelf?.length, 1],
              ['Đang đọc', shelf?.filter((b) => b.collection === groups[1]).length, 1],
              ['Đang mượn', summary?.checked_out, 'loans'],
              summary?.overdue > 0
                ? ['Quá hạn', summary.overdue, 'loans']
                : ['Sắp đến hạn', summary?.due_soon?.length, 'loans'],
            ].map(([name, count, to]) => (
              <button
                key={name}
                onClick={() => {
                  if (to === 'loans') location.hash = 'loans'
                  else {
                    setFilter(name === 'Đang đọc' ? name : '')
                    setSection(to)
                  }
                }}
              >
                <strong>{count ?? '—'}</strong>
                {name}
              </button>
            ))}
          </div>
          <div className="study-overview-grid">
          {user && updates?.fields?.length > 0 && (
            <section className="panel">
              <h2>Gợi ý theo ngành</h2>
              <p>Ưu tiên chủ đề đang theo dõi và loại trừ sách đã lưu.</p>
              <form
                className="study-inline-form"
                onSubmit={(e) => {
                  e.preventDefault()
                  setSuggested(null)
                  run('recommend', async (signal, isCurrent) => {
                    const data = await api('/study-recommendations?field=' + encodeURIComponent(field), { signal })
                    if (isCurrent()) setSuggested(data)
                  })
                }}
              >
                <label>
                  Ngành học
                  <select
                    required
                    disabled={busy}
                    value={field}
                    onChange={(e) => {
                      setField(e.target.value)
                      setSuggested(null)
                    }}
                  >
                    <option value="">Chọn ngành</option>
                    {updates.fields.map((name) => (
                      <option key={name}>{name}</option>
                    ))}
                  </select>
                </label>
                <button className="primary" disabled={!field || busy}>
                  Gợi ý tài liệu
                </button>
              </form>
              <div role="status">
                {suggested &&
                  (suggested.length
                    ? suggested.length + ' gợi ý cho ' + field
                    : 'Chưa có thêm tài liệu phù hợp.')}
              </div>
              {suggested && list(suggested)}
            </section>
          )}
          <section className="panel">
            <h2>Thông báo</h2>
            {updates && (
              <div>
                <p>Bản tin sách mới theo chủ đề · tối đa một email mỗi ngày</p>
                {updates.mail_enabled ? (
                  <button className="secondary" disabled={busy} onClick={() => mail('disable')}>
                    Tắt bản tin email
                  </button>
                ) : updates.mail_ready ? (
                  <>
                    <button disabled={busy} className="secondary" onClick={() => mail('request')}>
                      {verifyMail ? 'Gửi lại mã' : 'Gửi mã xác nhận tới ' + user.email}
                    </button>
                    {verifyMail && (
                      <form
                        onSubmit={(e) => {
                          e.preventDefault()
                          mail('confirm')
                        }}
                      >
                        <label>
                          Mã 6 chữ số · có hiệu lực 10 phút
                          <input
                            required
                            inputMode="numeric"
                            pattern="[0-9]{6}"
                            maxLength={6}
                            value={code}
                            onChange={(e) => setCode(e.target.value)}
                          />
                        </label>
                        <button className="primary" disabled={busy}>
                          Xác nhận nhận bản tin
                        </button>
                      </form>
                    )}
                  </>
                ) : (
                  <p>Theo dõi sách mới và lịch phục vụ trực tiếp tại đây.</p>
                )}
              </div>
            )}
            {summary?.borrow_block && (
              <div className="notice error">
                <Icon name="info" />
                <span>
                  {summary.borrow_block} <a href="#loans">Xem sách cần xử lý</a>
                </span>
              </div>
            )}
            {summary?.due_soon?.map((b) => (
              <p key={b.title + b.due_date}>
                {b.title} · Hạn trả {displayDate(b.due_date)}
              </p>
            ))}
            {!summary?.overdue && !summary?.due_soon?.length && (
              <p>{summary ? 'Không có sách sắp đến hạn.' : 'Chưa có thông tin hạn trả.'}</p>
            )}
            {updates?.available?.map((title, i) => (
              <p key={i}>Sách đã lưu còn bản theo kho nội bộ · {title}</p>
            ))}
            {(updates?.schedules || []).map((s, i) => (
              <p key={i}>
                Lịch nghỉ · {s.branch} ·{' '}
                {['Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy', 'Chủ Nhật'][s.weekday]} ·{' '}
                {displayDate(s.valid_from)} – {displayDate(s.valid_until)} {s.note}
              </p>
            ))}
            {(updates?.news || []).map((n, i) => (
              <p key={i}>
                {n.knowledge ? 'Tri thức cập nhật' : 'Tài liệu mới'} · {n.topic} · {n.title}
              </p>
            ))}
            {updates && (
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  follow(topic, true)
                }}
              >
                <div className="study-inline-form">
                  <label>
                    Theo dõi chủ đề mới (tối đa 10)
                    <input
                      required
                      minLength={2}
                      maxLength={80}
                      value={topic}
                      onChange={(e) => setTopic(e.target.value)}
                    />
                  </label>
                  <button disabled={busy} className="secondary">
                    Theo dõi
                  </button>
                </div>
                {(updates.topics || []).map((t) => (
                  <div className="inline-actions" key={t}>
                    <a href={'#catalog?q=' + encodeURIComponent(t) + '&sort=year_desc'}>{t}</a>
                    <button
                      type="button"
                      className="text-button"
                      disabled={busy}
                      onClick={() => follow(t, false)}
                    >
                      Bỏ theo dõi {t}
                    </button>
                  </div>
                ))}
              </form>
            )}
            {history?.length > 0 && (
              <>
                <h3>Trao đổi gần đây</h3>
                {history.slice(0, 3).map((c) => (
                  <button key={c.id} className="text-button" onClick={() => resume(c.id)}>
                    {c.title}
                  </button>
                ))}
              </>
            )}
          </section>
          </div>
          <section className="panel study-quick-cta">
            <div>
              <h2>Bắt đầu học</h2>
              <p>Hỏi trợ lý “Lộ trình học Python 8 tuần” hoặc “Tìm tài liệu cho đồ án học máy”.</p>
            </div>
            <a className="primary compact-action" href="#chat">Mở trợ lý</a>
          </section>
        </>
      )}
      {section === 1 && (
        <>
          <h2 className="sr-only">Tủ sách của bạn</h2>
          {candidate && !entries.some((b) => b.id === candidate.id) && (
            <section className="panel">
              <h2>Xác nhận lưu tài liệu</h2>
              {list([candidate])}
            </section>
          )}
          {user && !shelf && !error && (
            <p role="status" className="study-wait">
              Đang tải tủ sách…
            </p>
          )}
          <datalist id="study-groups">
            {options.map((g) => (
              <option key={g} value={g} />
            ))}
          </datalist>
          <div className="inline-actions">
            <label>
              Bộ sưu tập
              <select value={filter} onChange={(e) => setFilter(e.target.value)}>
                <option value="">Tất cả</option>
                {options.map((g) => (
                  <option key={g}>{g}</option>
                ))}
              </select>
            </label>
            <label>
              Định dạng
              <select value={style} onChange={(e) => setStyle(e.target.value)}>
                {CITATION_STYLES.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.label}
                  </option>
                ))}
              </select>
            </label>
            <button className="secondary" disabled={!shown.length} onClick={exportShelf}>
              Xuất {shown.length} trích dẫn
            </button>
          </div>
          {(!user || shelf !== null) && !shown.length && <p>Chọn “Nghiên cứu” để tìm và lưu tài liệu.</p>}
          {shown.map((b, i) => (
            <div key={b.id} className="panel">
              <ShelfEntry book={b} save={save} busy={busy} />
              {citations[i].missingFields.length > 0 && (
                <small>Thiếu {citations[i].missingFields.join(', ')}. Kiểm tra trước khi trích dẫn.</small>
              )}
            </div>
          ))}
          {local.length > 0 && (
            <details>
              <summary>Dấu trang trên thiết bị này</summary>
              {list(local.filter((b) => Number.isInteger(+b.id)))}
            </details>
          )}
        </>
      )}
      {section === 2 && (
        <section className="panel">
          <h2>Tìm tài liệu nghiên cứu</h2>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              setBooks(null)
              setPrompt(term)
              run('research', async (signal, isCurrent) => {
                const data = await api('/catalog?source=local&rerank=true&q=' + encodeURIComponent(term.trim()), { signal })
                if (isCurrent()) setBooks(data.items)
              })
            }}
          >
            <label>
              Chủ đề hoặc từ khóa
              <input
                required
                maxLength={200}
                value={term}
                onChange={(e) => setTerm(e.target.value)}
                placeholder="Ví dụ: Machine learning"
              />
            </label>
            <button className="primary" disabled={busy || !term.trim()}>
              Tìm trong thư viện
            </button>
          </form>
          <p>Chỉ tìm trong danh mục đã công bố trên website.</p>
          {busy && (
            <p role="status" className="study-wait">
              Đang xử lý…
            </p>
          )}
          {books && (
            <>
              <h3>Danh mục đã lưu · {prompt}</h3>
              <a href={'#catalog?q=' + encodeURIComponent(prompt) + '&sort=year_desc'}>
                Xem theo năm xuất bản
              </a>
              {!books.length && <p>Chưa tìm thấy tài liệu. Hãy đổi từ khóa.</p>}
              {['books', 'digital'].map((k) => {
                const rows = books.filter((b) => (b.kind === 'digital' ? 'digital' : 'books') === k)
                return (
                  rows.length > 0 && (
                    <div key={k}>
                      <h4>{k === 'books' ? 'Sách in' : 'Tài liệu số'}</h4>
                      {list(rows)}
                    </div>
                  )
                )
              })}
            </>
          )}
        </section>
      )}
      {privateStudyVisited && (
        <div hidden={section !== 3}>
          <Suspense fallback={<p role="status" className="study-wait">Đang tải trình đọc tệp riêng…</p>}>
            <PrivateStudy />
          </Suspense>
        </div>
      )}
    </div>
  )
}
