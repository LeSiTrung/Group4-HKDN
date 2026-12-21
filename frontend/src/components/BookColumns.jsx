import { useState } from 'react'

const FIELD_OPTIONS = {
  books: {
    title: 'Nhan đề',
    author: 'Tác giả',
    year: 'Năm xuất bản',
    kind: 'Loại tài liệu',
    subjects: 'Chủ đề',
    description: 'Mô tả',
    source_url: 'URL nguồn',
    checked_at: 'Ngày đối chiếu',
    published: 'Xuất bản',
    ignore: 'Bỏ qua',
  },
  knowledge: {
    title: 'Tiêu đề',
    question: 'Câu hỏi',
    aliases: 'Câu hỏi tương đương',
    keywords: 'Từ khóa',
    answer: 'Nội dung trả lời',
    category: 'Danh mục',
    source_title: 'Tên nguồn',
    source_url: 'URL nguồn',
    checked_at: 'Ngày đối chiếu',
    status: 'Trạng thái',
    published: 'Xuất bản',
    valid_from: 'Hiệu lực từ',
    valid_until: 'Hiệu lực đến',
    verified_by: 'Người xác minh',
    ignore: 'Bỏ qua',
  },
}

const REQUIRED_FIELDS = {
  books: ['title'],
  knowledge: ['question', 'answer'],
}

export default function BookColumns({
  target = 'books',
  files,
  edits,
  onChange,
  onApply,
  busy,
  background,
  modified,
}) {
  const [confirmed, setConfirmed] = useState(false)
  const fields = FIELD_OPTIONS[target] || FIELD_OPTIONS.books
  const required = REQUIRED_FIELDS[target] || REQUIRED_FIELDS.books
  const layouts = files.flatMap((file) =>
    (file.layouts || []).map((layout) => ({
      ...layout,
      filename: file.filename,
    })),
  )
  if (!layouts.length) return null
  const pending = Object.keys(edits).length > 0
  const unassigned = layouts.reduce(
    (count, layout) =>
      count +
      layout.columns.filter(
        (column) => !column.field && !column.ignored && !edits[column.key],
      ).length,
    0,
  )
  const missingAnyRequired = layouts.some((layout) => {
    const chosen = new Set(
      layout.columns.map((c) => edits[c.key]?.field ?? c.field ?? 'ignore'),
    )
    return required.some((req) => !chosen.has(req))
  })
  return (
    <details
      className="book-columns"
      open={unassigned > 0 || pending || missingAnyRequired}
    >
      <summary>
        Đối chiếu cột Excel / CSV
        {unassigned > 0 && ' · ' + unassigned + ' cột chưa dùng'}
      </summary>
      <p className="subtle">
        {background
          ? 'Muốn đổi cột, hãy chọn lại tệp và phân tích trực tiếp.'
          : 'Chọn trường tương ứng cho từng cột. Cùng tên cột sẽ dùng chung một quy tắc trong cả lô.'}
      </p>
      {layouts.map((layout, index) => {
        const chosenFields = layout.columns.map(
          (column) => edits[column.key]?.field ?? column.field ?? 'ignore',
        )
        const fieldCounts = {}
        for (const chosen of chosenFields) {
          if (chosen !== 'ignore') {
            fieldCounts[chosen] = (fieldCounts[chosen] || 0) + 1
          }
        }
        const missingRequired = required.filter((req) => !fieldCounts[req])
        return (
          <fieldset key={index} disabled={busy || background}>
            <legend>
              {layout.filename} · {layout.sheet} · dòng {layout.row}
            </legend>
            {missingRequired.length > 0 && (
              <p className="col-hint" role="status">
                Cần ghép cột bắt buộc:{' '}
                {missingRequired.map((req) => fields[req]).join(', ')}.
              </p>
            )}
            {layout.columns.map((column, colIdx) => {
              const repeated =
                layout.columns.filter((c) => c.key === column.key).length > 1
              const selectedField = chosenFields[colIdx]
              const conflictField =
                selectedField !== 'ignore' && fieldCounts[selectedField] > 1
              return (
                <label key={column.position}>
                  <span>
                    <b>{column.position}</b> {column.name}
                    {column.sample && (
                      <span className="col-sample">VD: {column.sample}</span>
                    )}
                    {conflictField && (
                      <small role="alert">
                        Trùng trường “{fields[selectedField]}” với cột khác — chỉ
                        cột đầu tiên được lấy
                      </small>
                    )}
                    {!conflictField && column.duplicate && !edits[column.key] && (
                      <small>Trùng trường, chưa lấy dữ liệu</small>
                    )}
                    {(!column.editable || repeated) && (
                      <small>Đổi tên cột trong tệp để ghép riêng</small>
                    )}
                  </span>
                  <select
                    disabled={!column.editable || repeated}
                    value={selectedField}
                    onChange={(event) => {
                      const next = { ...edits }
                      if (event.target.value === (column.field ?? 'ignore'))
                        delete next[column.key]
                      else
                        next[column.key] = {
                          name: column.name,
                          field: event.target.value,
                        }
                      setConfirmed(false)
                      onChange(next)
                    }}
                  >
                    {Object.entries(fields).map(([key, label]) => (
                      <option value={key} key={key}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
              )
            })}
          </fieldset>
        )
      })}
      {pending && (
        <>
          {modified && (
            <label className="checkbox-field import-overwrite">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)}
              />
              Phân tích lại sẽ thay thế các chỉnh sửa và lựa chọn trên bản xem
              trước này.
            </label>
          )}
          <div className="inline-actions">
            <button
              type="button"
              className="secondary"
              disabled={busy}
              onClick={() => {
                setConfirmed(false)
                onChange({})
              }}
            >
              Bỏ thay đổi cột
            </button>
            <button
              type="button"
              className="primary"
              disabled={busy || (modified && !confirmed)}
              onClick={onApply}
            >
              {busy ? 'Đang phân tích…' : 'Áp dụng và phân tích lại'}
            </button>
          </div>
        </>
      )}
    </details>
  )
}
