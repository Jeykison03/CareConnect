import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import axios, { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios'
import { MemoryRouter } from 'react-router'
import { vi } from 'vitest'
import { App } from '@/App'
import { ToastProvider } from '@/components/ui'
import { api } from '@/lib/api'
import { AuthProvider } from '@/lib/auth'
import type { Role, User } from '@/lib/types'

export interface Call { method: string; url: string; body: unknown; params: Record<string, unknown> }
type Reply = unknown | ((call: Call) => unknown)
export class Fail { constructor(public status: number, public code: string, public message: string) {} }

export const person = (role: Role): User => ({ id: `${role}-1`, email: `${role}@careconnect.test`, full_name: 'Aoife Byrne', role })
export const paged = <T,>(items: T[]) => ({ items, total: items.length, page: 1, size: 20 })

/** Runs the real app against a scripted server. Unknown requests fail the test loudly. */
export function openApp(path: string, user: User | null, routes: Record<string, Reply>) {
  const calls: Call[] = []
  const all: Record<string, Reply> = { 'GET /notifications': { ...paged([]), unread: 0 }, ...routes }
  vi.spyOn(axios, 'post').mockImplementation(async (url) => {
    if (url === '/api/auth/refresh' && user) return { data: { access_token: 'token', user } }
    throw new AxiosError('no session')
  })
  api.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
    const call: Call = { method: config.method!.toUpperCase(), url: config.url!, params: config.params ?? {}, body: config.data ? JSON.parse(config.data as string) : undefined }
    calls.push(call)
    const key = `${call.method} ${call.url}`
    if (!(key in all)) throw new Error(`Unexpected request: ${key}`)
    const reply = all[key], value = typeof reply === 'function' ? (reply as (c: Call) => unknown)(call) : reply
    const response = { data: value, status: 200, statusText: '', headers: new AxiosHeaders(), config }
    if (value instanceof Fail) throw new AxiosError(value.message, undefined, config, null, { ...response, status: value.status, data: { detail: { code: value.code, message: value.message } } })
    return response
  }
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={queries}><MemoryRouter initialEntries={[path]}><AuthProvider><ToastProvider><App /></ToastProvider></AuthProvider></MemoryRouter></QueryClientProvider>)
  return { calls, sent: (method: string, url: string) => calls.filter((c) => c.method === method && c.url === url) }
}
