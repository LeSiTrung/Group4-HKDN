import { useEffect, useRef, useState } from 'react'
import { api } from '../services/chatApi.js'
import { localTodayIso } from '../utils/download.js'
import { readableAnswer } from '../utils/readableAnswer.js'
import { SafeMarkdown } from '../utils/safeMarkdown.jsx'
import { foldSearch, safeTruncate } from '../utils/text.js'
import CategoryField from './CategoryField.jsx'
import SourcePicker from './SourcePicker.jsx'
import { ErrorNotice, Field, Icon, Modal, Status } from './UI.jsx'
import './knowledgeForm.css'

const NEEDS_VERIFYING = new Set(['hours', 'fees', 'policy'])
const STATUS_HELP = {
  needs_confirmation: 'Chatbot vẫn trả lời, kèm lời nhắc bạn đọc hỏi lại thư viện.',
  reviewed_public: 'Bạn đã đối chiếu nội dung với trang công khai ghi ở phần nguồn.',
  verified: 'Thư viện xác nhận nội dung này. Chatbot dùng mục này trước mọi câu trả lời có sẵn.',
}
const day = value => (value ? String(value).slice(0, 10) : '')
const lines = value => (Array.isArray(value) ? value.join('\n') : value || '')
const tidy = value => String(value || '').trim().replace(/\s+/g, ' ')

// One wording a line. On a single line of a new entry, commas separate wordings as well.
export function splitWordings(value, commas) {
  const text = String(value || '').trim()
  const parts = text.split(/[\n;]/)
  return (commas && parts.length === 1 ? text.split(',') : parts).map(tidy).filter(Boolean)
}

function startingDraft(entry, proposing) {
  // A returned suggestion is picked up where its author left it.
  const from = { ...entry, ...(proposing && entry.review_state === 'returned' ? entry.proposal : null) }
  return {
    question: from.question || '',
    aliases: lines(from.aliases),
    keywords: Array.isArray(from.keywords) ? from.keywords.join(', ') : from.keywords || '',
    answer: from.answer || '',
    title: from.title || '',
    category: from.category || 'general',
    source_title: from.source_title || '',
    source_url: from.source_url || '',
    checked_at: day(from.checked_at) || (entry.id ? '' : localTodayIso()),
    status: from.status || 'needs_confirmation',
    verified_by: from.verified_by || '',
    valid_from: day(from.valid_from),
    valid_until: day(from.valid_until),
  }
}

function problems(draft, { sending }) {
  const found = {}
  if (!draft.question.trim()) found.question = 'Hãy viết câu hỏi của bạn đọc.'
  if (!draft.answer.trim()) found.answer = 'Hãy viết câu trả lời.'
  if (!draft.source_title.trim()) found.source_title = 'Hãy ghi tên trang hoặc văn bản làm nguồn.'
  if (!/^https:\/\/[^\s/]+\.[^\s]+$/i.test(draft.source_url.trim())) found.source_url = 'Địa chỉ nguồn bắt đầu bằng https://'
  if (!draft.category.trim()) found.category = 'Hãy chọn danh mục.'
  if (!draft.checked_at) found.checked_at = 'Hãy ghi ngày đối chiếu nguồn.'
  else if (draft.checked_at > localTodayIso()) found.checked_at = 'Ngày đối chiếu không được ở tương lai.'
  if (draft.valid_from && draft.valid_until && draft.valid_from > draft.valid_until) found.valid_until = 'Ngày kết thúc phải từ ngày bắt đầu trở đi.'
  if (draft.status === 'verified') {
    if (!draft.verified_by.trim()) found.verified_by = 'Hãy ghi người hoặc đơn vị đã xác nhận.'
    if (NEEDS_VERIFYING.has(draft.category)) {
      if (!draft.valid_from) found.valid_from = 'Giờ mở cửa, mức phí và quy định cần ngày bắt đầu.'
      if (!draft.valid_until) found.valid_until ||= 'Giờ mở cửa, mức phí và quy định cần ngày kết thúc.'
    }
  }
  if (sending && draft.valid_until && draft.valid_until < localTodayIso()) found.valid_until ||= 'Mục đã hết hiệu lực. Hãy cập nhật ngày kết thúc.'
  return found
}

function Similar({ found, onOpen, busy }) {
  if (!found.length) return null
  return (
    <div className="notice warning-notice kb-found" role="status">
      <Icon name="info" />
      <div>
        <strong>{found[0].same ? 'Kho đã có mục trả lời đúng câu này' : 'Kho đã có câu gần giống'}</strong>
        <ul>
          {found.map(row => (
            <li key={row.id}>
              <span>{row.question} <span className={`badge ${row.published ? 'success' : 'warning'}`}>{row.published ? 'Đã xuất bản' : 'Bản nháp'}</span></span>
              <small>{row.answer}</small>
              {onOpen && <button type="button" className="text-button" disabled={busy} onClick={() => onOpen(row.id)}>Mở mục này để sửa</button>}
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

function Asked({ asked, onAdd }) {
  if (!asked.length) return null
  return (
    <div className="kb-asked">
      <small>Bạn đọc từng hỏi mà chatbot chưa trả lời được. Bấm để thêm vào cách hỏi khác:</small>
      <div className="inline-actions">
        {asked.map(row => (
          <button type="button" className="chip-button" key={row.question} onClick={() => onAdd(row.question)}>
            <Icon name="plus" size={14} />{row.question}{row.count > 1 ? ` (${row.count} lượt)` : ''}
          </button>
        ))}
      </div>
    </div>
  )
}

function TryOut({ draft, entryId, wordings, body, onAdd }) {
  const [ask, setAsk] = useState('')
  const [result, setResult] = useState(null)
  const [failure, setFailure] = useState('')
  const [asking, setAsking] = useState(false)
  const request = useRef(null)
  useEffect(() => () => request.current?.abort(), [])
  const ready = draft.question.trim() && draft.answer.trim()

  async function run() {
    const text = tidy(ask) || tidy(draft.question)
    request.current?.abort()
    const controller = new AbortController()
    request.current = controller
    setAsking(true)
    setFailure('')
    try {
      const { title, question, answer, aliases, keywords, category, source_title, source_url, status, verified_by, valid_from, valid_until } = body()
      const data = await api('/admin/knowledge/try', { method: 'POST', signal: controller.signal, body: {
        ask: text, ...(entryId ? { entry_id: entryId } : {}),
        draft: { title, question, answer, aliases, keywords, category, source_title, source_url, status, verified_by, valid_from, valid_until },
      } })
      if (!controller.signal.aborted) setResult({ ...data, asked: text })
    } catch (err) {
      if (!controller.signal.aborted) { setResult(null); setFailure(err.message) }
    } finally {
      if (!controller.signal.aborted) setAsking(false)
    }
  }
  const listed = result && wordings.some(wording => foldSearch(wording) === foldSearch(result.asked))
  return (
    <section className="kb-try" aria-label="Hỏi thử chatbot">
      <h3>Hỏi thử trước khi xuất bản</h3>
      <p className="subtle">Chatbot trả lời như khi mục này đã xuất bản. Không có gì được lưu và bạn đọc không nhìn thấy.</p>
      <div className="kb-try-row">
        <input aria-label="Câu muốn hỏi thử" value={ask} maxLength={500} placeholder={tidy(draft.question) || 'Viết như bạn đọc sẽ hỏi…'}
          onChange={event => setAsk(event.target.value)}
          onKeyDown={event => { if (event.key === 'Enter') { event.preventDefault(); if (ready && !asking) run() } }} />
        <button type="button" className="secondary" disabled={!ready || asking} onClick={run}><Icon name="chat" size={16} />{asking ? 'Đang hỏi…' : 'Hỏi thử'}</button>
      </div>
      {!ready && <small className="subtle">Viết câu hỏi và câu trả lời trước rồi hỏi thử.</small>}
      <ErrorNotice>{failure}</ErrorNotice>
      <div aria-live="polite">
        {result && (
          <div className="kb-reply">
            <div className="inline-actions">
              <span className={`badge ${result.uses_draft ? 'success' : 'warning'}`}>{result.uses_draft ? 'Chatbot dùng mục này' : 'Chatbot chưa dùng mục này'}</span>
              <Status value={result.status} />
            </div>
            <p className="kb-asked-text">“{result.asked}”</p>
            <div className="kb-reply-text"><SafeMarkdown text={readableAnswer(result.answer || '')} /></div>
            {!result.uses_draft && (
              <p className="kb-advice">
                {result.instead ? <>Đang trả lời bằng mục “{result.instead.question}”. </> : null}
                {!listed
                  ? <button type="button" className="text-button" onClick={() => onAdd(result.asked)}>Thêm câu này vào cách hỏi khác rồi hỏi thử lại</button>
                  : draft.status !== 'verified' && <>Nếu thư viện đã xác nhận nội dung, hãy chọn trạng thái “Đã xác minh” để chatbot ưu tiên mục này.</>}
              </p>
            )}
            {result.in_force === false && <p className="kb-advice">Hôm nay nằm ngoài khoảng hiệu lực, nên bạn đọc chưa thấy mục này.</p>}
          </div>
        )}
      </div>
    </section>
  )
}

export default function KnowledgeForm({ entry, isAdmin, busy, error, conflict, current, onSave, onClose, onOpenEntry }) {
  const proposing = Boolean(entry.published) && !isAdmin
  const [draft, setDraft] = useState(() => startingDraft(entry, proposing))
  const [dirty, setDirty] = useState(false)
  const [errors, setErrors] = useState({})
  const [sources, setSources] = useState([])
  const [check, setCheck] = useState({ similar: [], asked: [] })
  const [detailsOpen, setDetailsOpen] = useState(false)
  const checked = useRef('')
  const checking = useRef(null)
  const form = useRef(null)

  function change(key, value) {
    setDraft(held => ({ ...held, [key]: value }))
    setDirty(true)
    if (errors[key]) setErrors(({ [key]: _, ...rest }) => rest)
  }
  const field = key => ({ value: draft[key], onChange: event => change(key, event.target.value) })
  const aliases = draft.aliases === lines(entry.aliases) && Array.isArray(entry.aliases) ? entry.aliases : splitWordings(draft.aliases, !entry.id)
  const wordings = [draft.question, ...aliases]

  useEffect(() => {
    const controller = new AbortController()
    api('/admin/knowledge/sources', { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted && Array.isArray(data)) setSources(data.filter(row => row?.url && row.title)) })
      .catch(() => { /* The source can still be typed. */ })
    return () => { controller.abort(); checking.current?.abort() }
  }, [])

  async function lookForSame(question) {
    const text = tidy(question)
    if (!text || checked.current === text) return
    checked.current = text
    checking.current?.abort()
    const controller = new AbortController()
    checking.current = controller
    try {
      const data = await api('/admin/knowledge/check', { method: 'POST', signal: controller.signal, body: { question: text, aliases, ...(entry.id ? { entry_id: entry.id } : {}) } })
      if (!controller.signal.aborted) setCheck({ similar: Array.isArray(data?.similar) ? data.similar : [], asked: Array.isArray(data?.asked) ? data.asked : [] })
    } catch {
      if (!controller.signal.aborted) checked.current = ''
    }
  }
  const openedWith = useRef(entry.question)
  useEffect(() => { if (openedWith.current) void lookForSame(openedWith.current) }, [])

  function addWording(text) {
    if (wordings.some(wording => foldSearch(wording) === foldSearch(text))) return
    change('aliases', [...aliases, text].join('\n'))
    setCheck(held => ({ ...held, asked: held.asked.filter(row => row.question !== text) }))
  }

  function body() {
    const optional = value => value.trim() || null
    return {
      title: draft.title.trim() || safeTruncate(tidy(draft.question), 120, { wordBoundary: true }),
      question: draft.question.trim(),
      aliases: aliases.slice(0, 30),
      keywords: draft.keywords.split(/[,;\n]/).map(tidy).filter(Boolean).slice(0, 40),
      answer: draft.answer.trim(),
      category: draft.category.trim(),
      source_title: draft.source_title.trim(),
      source_url: draft.source_url.trim(),
      checked_at: draft.checked_at,
      status: draft.status,
      valid_from: optional(draft.valid_from),
      valid_until: optional(draft.valid_until),
      verified_by: optional(draft.verified_by),
    }
  }

  function send(step) {
    const found = problems(draft, { sending: step !== 'draft' })
    setErrors(found)
    if (Object.keys(found).length) {
      if (['title', 'keywords', 'checked_at', 'valid_from', 'valid_until'].some(key => found[key])) setDetailsOpen(true)
      setTimeout(() => {
        const first = form.current?.querySelector('[aria-invalid="true"]')
        first?.focus()
        first?.scrollIntoView?.({ block: 'center' })
      })
      return
    }
    onSave(body(), step)
  }

  const datesNeeded = draft.status === 'verified' && NEEDS_VERIFYING.has(draft.category)
  const validity = (
    <div className="form-grid">
      <Field label="Hiệu lực từ (nếu có)" error={errors.valid_from}><input type="date" {...field('valid_from')} /></Field>
      <Field label="Hiệu lực đến (nếu có)" error={errors.valid_until}><input type="date" {...field('valid_until')} /></Field>
    </div>
  )
  const heading = proposing ? 'Đề xuất sửa mục đã xuất bản' : entry.id ? 'Chỉnh sửa tri thức' : 'Thêm mục tri thức'
  return (
    <Modal title={heading} className="knowledge-dialog" unsavedChanges={dirty} onClose={() => { if (!busy) onClose() }}>
      <form className="stack" noValidate ref={form} onSubmit={event => { event.preventDefault(); send(proposing ? 'propose' : entry.published ? 'publish' : 'draft') }}>
        {entry.review_state === 'returned' && entry.review_note && <div className="notice warning-notice"><Icon name="info" /><span><strong>Bản gửi trước được trả lại:</strong> {entry.review_note}</span></div>}
        {('_previousAnswer' in entry) && (
          <div className="notice review-content">
            <strong>Chỉ để tham khảo</strong>
            {entry._readerComment && <p className="message-content">Nhận xét của bạn đọc — {entry._readerComment}</p>}
            {entry._previousAnswer && <p className="message-content">Câu trả lời đã gửi — {entry._previousAnswer}</p>}
            <p>Hãy bỏ thông tin cá nhân khỏi tiêu đề và câu hỏi, rồi viết câu trả lời dựa trên nguồn đã kiểm tra.</p>
          </div>
        )}
        <Field label="Câu hỏi chính" hint="Viết như bạn đọc sẽ hỏi, ví dụ: Làm thẻ thư viện ở đâu?" error={errors.question}>
          <input data-autofocus maxLength={500} {...field('question')} onBlur={event => { void lookForSame(event.target.value) }} />
        </Field>
        <Similar found={check.similar} busy={busy} onOpen={dirty && draft.answer.trim() ? null : onOpenEntry} />
        <Field label="Câu hỏi tương đương" hint={`Mỗi dòng một cách hỏi khác. ${aliases.length ? `Đang có ${aliases.length} cách hỏi.` : 'Càng nhiều cách hỏi, chatbot càng dễ nhận ra.'}`}>
          <textarea rows={Math.min(6, Math.max(2, draft.aliases.split('\n').length))} maxLength={4000} {...field('aliases')} />
        </Field>
        <Asked asked={check.asked} onAdd={addWording} />
        <Field label="Nội dung trả lời" hint="Trả lời thẳng ở câu đầu. Dùng **chữ đậm** và dòng bắt đầu bằng “- ” để tạo danh sách." error={errors.answer}>
          <textarea rows={7} maxLength={12000} {...field('answer')} />
        </Field>
        <fieldset className="kb-group">
          <legend>Nguồn</legend>
          <SourcePicker sources={sources} title={draft.source_title} url={draft.source_url} onPick={row => {
            change('source_title', row.title)
            change('source_url', row.url)
            setErrors(({ source_title: _t, source_url: _u, ...rest }) => rest)
          }} />
          <div className="form-grid">
            <Field label="Tên nguồn" error={errors.source_title}><input maxLength={200} {...field('source_title')} /></Field>
            <Field label="URL nguồn" error={errors.source_url}><input type="url" inputMode="url" placeholder="https://…" maxLength={1000} {...field('source_url')} /></Field>
          </div>
        </fieldset>
        <div className="form-grid">
          <CategoryField value={draft.category} error={errors.category} onChange={value => change('category', value)} />
          <Field label="Trạng thái kiểm duyệt" hint={STATUS_HELP[draft.status]}>
            <select {...field('status')}>
              <option value="needs_confirmation">Cần xác nhận</option>
              <option value="reviewed_public">Đã duyệt nguồn công khai</option>
              <option value="verified">Đã xác minh</option>
            </select>
          </Field>
        </div>
        {NEEDS_VERIFYING.has(draft.category) && draft.status !== 'verified' && (
          <p className="kb-advice">Giờ mở cửa, mức phí và quy định chỉ được trả lời dứt khoát khi thư viện đã xác minh.</p>
        )}
        {(draft.status === 'verified' || draft.verified_by) && (
          <Field label="Người / đơn vị xác minh" error={errors.verified_by}><input maxLength={100} {...field('verified_by')} /></Field>
        )}
        {datesNeeded && validity}
        <details className="kb-more" open={detailsOpen} onToggle={event => setDetailsOpen(event.currentTarget.open)}>
          <summary>Thêm chi tiết <small>tiêu đề, từ khóa, ngày đối chiếu{datesNeeded ? '' : ', thời gian hiệu lực'}</small></summary>
          <div className="stack">
            <Field label="Tiêu đề" hint="Bỏ trống thì lấy theo câu hỏi."><input maxLength={200} {...field('title')} /></Field>
            <Field label="Từ khóa" hint="Ngăn cách bằng dấu phẩy."><input maxLength={2000} {...field('keywords')} /></Field>
            <Field label="Ngày đối chiếu" error={errors.checked_at}><input type="date" max={localTodayIso()} {...field('checked_at')} /></Field>
            {!datesNeeded && validity}
          </div>
        </details>
        <TryOut draft={draft} entryId={entry.id} wordings={wordings} body={body} onAdd={addWording} />
        {conflict && current && (
          <aside className="panel stack">
            <strong>Bản hiện có trong kho · {current.title}</strong>
            <span>{current.question}</span><p className="editorial-answer">{current.answer}</p>
            <span>{current.source_url}</span>
            <small>Nội dung bạn đang soạn vẫn ở trên. Sao chép phần muốn giữ trước khi đóng và mở lại bản mới.</small>
          </aside>
        )}
        {proposing && <p className="kb-advice">Bạn đọc vẫn thấy nội dung cũ cho tới khi quản trị viên duyệt đề xuất này.</p>}
        <ErrorNotice>{error || (Object.keys(errors).length ? 'Còn ô chưa đúng. Hãy xem dòng nhắc dưới từng ô.' : '')}</ErrorNotice>
        <div className="form-actions">
          <button className="secondary" type="button" disabled={busy} onClick={onClose}>Hủy</button>
          {proposing
            ? <button className="primary" disabled={busy || Boolean(conflict)}>{busy ? 'Đang gửi…' : 'Gửi đề xuất sửa'}</button>
            : entry.published ? <>
              <button type="button" className="secondary" disabled={busy || Boolean(conflict)} onClick={() => send('draft')}>Lưu và gỡ xuất bản</button>
              <button className="primary" disabled={busy || Boolean(conflict)}>{busy ? 'Đang lưu…' : 'Lưu thay đổi'}</button>
            </> : <>
              <button className="secondary" disabled={busy || Boolean(conflict)}>{busy ? 'Đang lưu…' : 'Lưu bản nháp'}</button>
              <button type="button" className="primary" disabled={busy || Boolean(conflict)} onClick={() => send(isAdmin ? 'publish' : 'submit')}>{isAdmin ? 'Lưu và xuất bản' : 'Lưu và gửi duyệt'}</button>
            </>}
        </div>
      </form>
    </Modal>
  )
}
