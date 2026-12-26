import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios'
import type { Session } from './types'

/** The access token lives in memory only. The refresh token is an httpOnly cookie we cannot read. */
let accessToken: string | null = null
let onSignedOut: () => void = () => {}
let refreshing: Promise<Session> | null = null

export const api = axios.create({ baseURL: '/api', withCredentials: true })

export const setAccessToken = (token: string | null) => { accessToken = token }
export const setSignedOutHandler = (handler: () => void) => { onSignedOut = handler }

/** Several requests can fail at once, so they all share one refresh. */
export function refreshSession(): Promise<Session> {
  refreshing ??= axios
    .post<Session>('/api/auth/refresh', null, { withCredentials: true })
    .then(({ data }) => {
      setAccessToken(data.access_token)
      return data
    })
    .finally(() => { refreshing = null })
  return refreshing
}

api.interceptors.request.use((config) => {
  if (accessToken) config.headers.Authorization = `Bearer ${accessToken}`
  return config
})

api.interceptors.response.use(undefined, async (error: AxiosError) => {
  const request = error.config as (InternalAxiosRequestConfig & { retried?: boolean }) | undefined
  if (error.response?.status !== 401 || !request || request.retried || request.url?.startsWith('/auth/log')) throw error
  request.retried = true
  try {
    await refreshSession()
  } catch {
    setAccessToken(null)
    onSignedOut()
    throw error
  }
  return api(request)
})

interface ErrorBody { detail?: { code?: string; message?: string; fields?: { field: string; message: string }[] } }

export function errorCode(error: unknown): string | undefined {
  return axios.isAxiosError<ErrorBody>(error) ? error.response?.data?.detail?.code : undefined
}

export function errorMessage(error: unknown): string {
  if (!axios.isAxiosError<ErrorBody>(error)) return 'Something went wrong. Please try again.'
  if (!error.response) return 'We could not reach CareConnect. Check your connection and try again.'
  const detail = error.response.data?.detail
  if (detail?.fields?.length) {
    // Built-in checks ("Input should be less than 45") need the field name to make sense.
    return detail.fields.map(({ field, message }) => {
      const generic = /^(Input|String|Field|List|Extra)/.test(message)
      return generic || detail.fields!.length > 1 ? `${field.replace(/[_.]/g, ' ')}: ${message}` : message
    }).join(' · ')
  }
  return detail?.message ?? 'Something went wrong. Please try again.'
}

export const get = <T>(url: string, params?: Record<string, unknown>) =>
  api.get<T>(url, { params }).then((response) => response.data)
