// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { applyTheme, revealTheme } from '../src/utils/theme.js'

const root = document.documentElement
const button = document.createElement('button')

afterEach(() => {
  delete document.startViewTransition
  vi.unstubAllGlobals()
  localStorage.clear()
  delete root.dataset.theme
})

it('switches immediately when reduced motion is requested', () => {
  applyTheme('light')
  vi.stubGlobal('matchMedia', () => ({ matches: true }))
  document.startViewTransition = vi.fn()
  revealTheme('dark', button, vi.fn())
  expect(document.startViewTransition).not.toHaveBeenCalled()
  expect(root.dataset.theme).toBe('dark')
})

it('ignores a superseded snapshot and clears its reveal origin', async () => {
  applyTheme('light')
  const notify = vi.fn()
  const transition = { ready: Promise.resolve(), finished: Promise.resolve(), skipTransition: vi.fn() }
  document.startViewTransition = vi.fn(() => transition)
  revealTheme('dark', button, notify)
  const [lateUpdate] = document.startViewTransition.mock.calls[0]
  revealTheme('light', button, notify)
  lateUpdate()
  await transition.finished
  expect(transition.skipTransition).toHaveBeenCalledOnce()
  expect(notify).toHaveBeenCalledExactlyOnceWith('light')
  expect(root.classList.contains('theme-reveal')).toBe(false)
  expect(root.style.getPropertyValue('--reveal-origin')).toBe('')
})
