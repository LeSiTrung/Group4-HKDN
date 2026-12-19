import { useState } from 'react'
import { api } from '../services/chatApi.js'
import './study.css'

function Compare({ a, b }) {
  const [status, setStatus] = useState('')
  async function compare() {
    setStatus('Đang đối chiếu…')
    try {
      const { label } = await api('/admin/tasks/compare/' + a.id + '/' + b.id, { method: 'POST', body: {} })
      setStatus(
        { CONFLICT: 'Có thể mâu thuẫn', COMPATIBLE: 'Có thể tương thích', UNKNOWN: 'Chưa đủ dữ liệu' }[
          label
        ] + ' · Cần nhân viên xác minh.',
      )
    } catch (e) {
      setStatus(e.message)
    }
  }
  return (
    <>
      <button className="secondary" disabled={status === 'Đang đối chiếu…'} onClick={compare}>
        Đối chiếu bằng AI
      </button>
      <p role="status">{status}</p>
    </>
  )
}

export default function Tasks({ data, user, busy, mutate }) {
  const [title, setTitle] = useState('')
  if (!data?.items || !data.staff) return null
  const { items, staff, expiry, conflicts, pending } = data
  return (
    <div className="study">
      <section className="panel">
        <h2>Cần xử lý</h2>
        <p>
          Tạo tối đa 25 việc cho chính bạn từ các mục hết hạn, sắp hết hạn trong 14 ngày hoặc cần xác nhận. Bỏ
          qua việc tự động còn mở.
        </p>
        <button
          className="secondary"
          disabled={busy}
          onClick={() =>
            mutate('tasks/renew-review', {
              body: {},
              message: ({ created }) =>
                created
                  ? `Đã giao cho bạn ${created} việc xác minh FAQ.`
                  : 'Không có FAQ mới cần giao. Các việc đang mở được giữ nguyên.',
            })
          }
        >
          Nhận việc xác minh FAQ
        </button>
        <p>
          {pending} mục chờ duyệt · {expiry.summary.expiring_total} sắp hết hạn ·{' '}
          {expiry.summary.expired_total} hết hạn
        </p>
        <div className="inline-actions">
          <a href="#admin/knowledge">Kiểm duyệt</a>
          <a href="#admin/gaps">Câu hỏi còn thiếu</a>
          <a href="#admin/feedback">Phản hồi</a>
        </div>
        {[...expiry.knowledge_expired, ...expiry.knowledge_expiring].map((r) => (
          <button
            className="text-button"
            key={r.id}
            onClick={() => setTitle('Rà soát #' + r.id + ' · ' + r.title)}
          >
            {r.title} · {r.valid_until}
          </button>
        ))}
        <h3>{conflicts.length} cặp cùng câu hỏi, khác câu trả lời</h3>
        <p>{data.similar?.length || 0} cặp gần nghĩa gợi ý từ 500 mục mới nhất. AI chỉ hỗ trợ rà soát.</p>
        {[...conflicts, ...(data.similar || [])].map(([a, b]) => (
          <details key={[a.id, b.id, a.answer, b.answer].join('|')}>
            <summary>
              {a.question}
              {b.question && b.question !== a.question && ' ↔ ' + b.question}
            </summary>
            {[a, b].map((r) => (
              <div key={r.id}>
                <strong>
                  #{r.id} · {r.source_url}
                </strong>
                <p>{r.answer}</p>
              </div>
            ))}
            <Compare a={a} b={b} />
            <button className="secondary" onClick={() => setTitle('Đối chiếu #' + a.id + ' và #' + b.id)}>
              Tạo việc đối chiếu
            </button>
          </details>
        ))}
      </section>
      <section className="panel">
        <h2>Phân công</h2>
        <form
          onSubmit={async (e) => {
            e.preventDefault()
            const body = Object.fromEntries(new FormData(e.currentTarget))
            if (await mutate('tasks', { body })) setTitle('')
          }}
        >
          <label>
            Công việc
            <input
              name="title"
              required
              maxLength={180}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>
          <div className="inline-actions">
            <label>
              Người phụ trách
              <select name="owner" defaultValue={user?.id}>
                {staff.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Hạn xử lý
              <input type="date" required name="deadline" />
            </label>
            <button disabled={busy} className="primary">
              Giao việc
            </button>
          </div>
        </form>
        <div className="inline-actions">
          <button
            className="secondary"
            onClick={async () => {
              const { report } = await import('../utils/report.js')
              report(
                [
                  ['Công việc', 'Phụ trách', 'Thời hạn', 'Kết luận'],
                  ...items.map((t) => [t.title, t.name, t.deadline, t.resolution]),
                ],
                'cong-viec-uth',
              )
            }}
          >
            Xuất Excel công việc
          </button>
          <button className="secondary" onClick={() => window.print()}>
            In / lưu PDF
          </button>
        </div>
        {items.map((t) => (
          <article className="study-entry" key={t.id}>
            <h3>{t.title}</h3>
            <p>
              {t.name || 'Chưa phân công'} · {t.deadline}
            </p>
            {t.done ? (
              <p>Đã xử lý · {t.resolution}</p>
            ) : (
              ((user?.id != null && t.owner === user.id) || user?.role === 'admin') && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    mutate('tasks/' + t.id + '/close', {
                      body: { resolution: e.currentTarget.elements.resolution.value },
                    })
                  }}
                >
                  <label>
                    Kết luận
                    <input name="resolution" required maxLength={500} />
                  </label>
                  <button className="secondary" disabled={busy}>
                    Hoàn tất
                  </button>
                </form>
              )
            )}
          </article>
        ))}
      </section>
    </div>
  )
}
