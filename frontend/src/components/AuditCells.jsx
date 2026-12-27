import { AUDIT_ACTION_LABELS } from '../utils/auditLabels.js'
import { formatVnd } from '../utils/loans.js'

function describeTarget({ action, target }) {
  if (!action?.startsWith('circulation.')) return target
  const loan = /^loan:(\d+):book:(\d+)$/.exec(target)
  if (loan) return `Phiếu #${loan[1]} · Sách #${loan[2]}`
  const fee = /^loan:(\d+):amount:(\d+)$/.exec(target)
  if (fee) return `Phiếu #${fee[1]} · ${formatVnd(fee[2])}`
  const stock = /^book:(\d+):copies:(\d+)$/.exec(target)
  if (stock) return `Sách #${stock[1]} · ${stock[2]} bản`
  return target
}

export default function AuditCells({ entry }) {
  const label = AUDIT_ACTION_LABELS[entry.action]
  return (
    <>
      <td>
        {label ? (
          <details>
            <summary title={entry.action}>{label}</summary>
            <code>{entry.action}</code>
          </details>
        ) : <code>{entry.action}</code>}
      </td>
      <td className="break-all" title={entry.target}>{describeTarget(entry)}</td>
    </>
  )
}
