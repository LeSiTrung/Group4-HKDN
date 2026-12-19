// @vitest-environment jsdom
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import React, { Suspense } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { unzipSync, strFromU8 } from 'fflate'
import * as lazyViews from '../src/components/lazyViews.js'
import * as eagerViews from './eagerViews.js'
import { safeFormula as formulaSafeFormula } from '../src/utils/formula.js'
import { invalidRows, safeFormula as reportSafeFormula, workbook } from '../src/utils/report.js'
import Tasks from '../src/components/Tasks.jsx'
import Study from '../src/components/Study.jsx'

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
})

afterEach(() => {
  cleanup()
  lazyViews.resetLazyViews()
  vi.restoreAllMocks()
})

describe('lazyViews / eagerViews parity and lazyWithPreload lifecycle', () => {
  it('exports the exact same view surface in lazyViews.js and eagerViews.js', () => {
    const helperNames = new Set(['lazyWithPreload', 'resetLazyViews'])
    const lazyExportNames = Object.keys(lazyViews)
      .filter(name => !helperNames.has(name))
      .sort()
    const eagerExportNames = Object.keys(eagerViews).sort()

    expect(lazyExportNames).toEqual(eagerExportNames)

    for (const name of eagerExportNames) {
      if (name === 'preloadAdminTab') {
        expect(typeof lazyViews[name]).toBe('function')
        expect(typeof eagerViews[name]).toBe('function')
        continue
      }
      expect(typeof lazyViews[name]).toBe('function')
      expect(typeof lazyViews[name].preload).toBe('function')
      expect(typeof lazyViews[name].reset).toBe('function')
      expect(typeof eagerViews[name]).toBe('function')
      expect(typeof eagerViews[name].preload).toBe('function')
    }
  })

  it('resolves named AuthModal export cleanly via lazyViews.AuthModal', async () => {
    await lazyViews.AuthModal.preload()
    render(
      <Suspense fallback={<span>loading</span>}>
        <lazyViews.AuthModal onClose={() => {}} onSuccess={() => {}} />
      </Suspense>,
    )
    expect(await screen.findByRole('dialog')).toBeTruthy()
  })

  it('safely handles preloadAdminTab for inline and unknown tab ids', async () => {
    await expect(lazyViews.preloadAdminTab('knowledge')).resolves.toBeUndefined()
    await expect(lazyViews.preloadAdminTab('jobs')).resolves.toBeUndefined()
    await expect(lazyViews.preloadAdminTab('schedules')).resolves.toBeUndefined()
    await expect(lazyViews.preloadAdminTab('nonexistent')).resolves.toBeUndefined()
    await expect(eagerViews.preloadAdminTab('gaps')).resolves.toBeUndefined()
  })

  it('caches resolved lazyWithPreload modules and recovers cleanly after reset or rejection', async () => {
    let attempts = 0
    let fail = true
    const Demo = lazyViews.lazyWithPreload(() => {
      attempts++
      if (fail) return Promise.reject(new Error('network down'))
      return Promise.resolve({ default: ({ label }) => <p>{label}</p> })
    })

    // Rejected preload resolves silently and leaves loader retryable
    await expect(Demo.preload()).resolves.toBeUndefined()
    expect(attempts).toBe(1)

    // Subsequent preload succeeds and caches the resolved component
    fail = false
    await Demo.preload()
    expect(attempts).toBe(2)

    render(
      <Suspense fallback={<span>loading</span>}>
        <Demo label="Đã tải lazy" />
      </Suspense>,
    )
    expect(screen.getByText('Đã tải lazy')).toBeTruthy()

    // Calling preload again reuses cached promise without re-invoking loader
    await Demo.preload()
    expect(attempts).toBe(2)

    // Calling reset clears pending/lazy wrapper safely
    Demo.reset()
    render(
      <Suspense fallback={<span>loading</span>}>
        <Demo label="Giữ module đã tải" />
      </Suspense>,
    )
    expect(screen.getByText('Giữ module đã tải')).toBeTruthy()
  })
})

describe('formula.js / report.js split and dynamic Excel export', () => {
  it('re-exports the exact same safeFormula implementation from report.js without pulling fflate into formula.js', () => {
    const formulaSource = readFileSync(resolve(process.cwd(), 'src/utils/formula.js'), 'utf8')
    expect(formulaSource).not.toMatch(/fflate/)
    expect(reportSafeFormula).toBe(formulaSafeFormula)
    expect(formulaSafeFormula('=SUM(A1:A2)')).toBe("'=SUM(A1:A2)")
    expect(formulaSafeFormula(' +cmd')).toBe("' +cmd")
    expect(formulaSafeFormula('\t-1+1')).toBe("'\t-1+1")
    expect(formulaSafeFormula('\r\n@evil')).toBe("'\r\n@evil")
    expect(formulaSafeFormula('A\x00B\x07C')).toBe('ABC')
    expect(formulaSafeFormula(null)).toBe('')
    expect(formulaSafeFormula(undefined)).toBe('')
    expect(formulaSafeFormula('An toàn 100%')).toBe('An toàn 100%')
  })

  it('preserves synchronous workbook() and invalidRows() exports for existing callers', () => {
    const rows = invalidRows([
      { valid: false, source_file: 'a.xlsx', origin: 'row 2', errors: ['bad'], data: { title: '=1+1' } },
    ])
    const archive = unzipSync(workbook(rows))
    const sheetXml = strFromU8(archive['xl/worksheets/sheet1.xml'])
    expect(sheetXml).toContain("'=1+1")
    expect(sheetXml).toContain('a.xlsx · row 2')
  })

  it('dynamically imports report.js when clicking Excel export in Tasks', async () => {
    let capturedBlob = null
    const origCreateObjectURL = URL.createObjectURL
    const origRevokeObjectURL = URL.revokeObjectURL
    URL.createObjectURL = vi.fn(blob => {
      capturedBlob = blob
      return 'blob:test-xlsx'
    })
    URL.revokeObjectURL = vi.fn()
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})

    try {
      const data = {
        items: [{ id: 1, title: '=Check FAQ', name: 'An', deadline: '2026-12-31', resolution: 'OK', done: true }],
        staff: [{ id: 1, name: 'An' }],
        expiry: { summary: { expiring_total: 0, expired_total: 0 }, knowledge_expired: [], knowledge_expiring: [] },
        conflicts: [],
        pending: 0,
      }
      render(<Tasks data={data} user={{ id: 1, role: 'admin' }} busy={false} mutate={vi.fn()} />)
      fireEvent.click(screen.getByRole('button', { name: 'Xuất Excel công việc' }))

      await waitFor(() => expect(clickSpy).toHaveBeenCalledTimes(1))
      expect(capturedBlob).toBeInstanceOf(Blob)
      expect(capturedBlob.type).toBe('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
      const bytes = new Uint8Array(await capturedBlob.arrayBuffer())
      const sheetXml = strFromU8(unzipSync(bytes)['xl/worksheets/sheet1.xml'])
      expect(sheetXml).toContain("'=Check FAQ")
    } finally {
      URL.createObjectURL = origCreateObjectURL
      URL.revokeObjectURL = origRevokeObjectURL
    }
  })

  it('defers PrivateStudy mount until the Đọc tệp riêng tab is opened and preserves it across tab switches', () => {
    render(<Study />)
    expect(screen.queryByText('Đọc và đối chiếu tài liệu')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Đọc tệp riêng' }))
    const heading = screen.getByText('Đọc và đối chiếu tài liệu')
    expect(heading.closest('[hidden]')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Tổng quan' }))
    expect(screen.getByText('Đọc và đối chiếu tài liệu').closest('[hidden]')).not.toBeNull()
  })
})
