import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

// Pages are loaded on demand, and the first import in a cold run can take a few seconds.
configure({ asyncUtilTimeout: 45_000 })
afterEach(() => { cleanup(); vi.restoreAllMocks() })
window.scrollTo = () => {}
HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.open = true }
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) { this.open = false }
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} }
