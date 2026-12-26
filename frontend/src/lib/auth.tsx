import { useQueryClient } from '@tanstack/react-query'
import { createContext, use, useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, refreshSession, setAccessToken, setSignedOutHandler } from './api'
import type { Session, User } from './types'

interface Auth {
  user: User | null
  /** True until we know whether an earlier session can be restored. */
  restoring: boolean
  signIn: (session: Session) => void
  signOut: () => Promise<void>
}
const AuthContext = createContext<Auth | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [restoring, setRestoring] = useState(true)
  const queries = useQueryClient()

  const clear = useCallback(() => {
    setAccessToken(null)
    setUser(null)
    queries.clear() // never leave one person's records in memory for the next
  }, [queries])

  useEffect(() => {
    setSignedOutHandler(clear)
    refreshSession().then((session) => setUser(session.user), () => {}).finally(() => setRestoring(false))
  }, [clear])

  const value = useMemo<Auth>(() => ({
    user,
    restoring,
    signIn: (session) => {
      queries.clear()
      setAccessToken(session.access_token)
      setUser(session.user)
    },
    signOut: async () => {
      await api.post('/auth/logout').catch(() => {})
      clear()
    },
  }), [user, restoring, queries, clear])
  return <AuthContext value={value}>{children}</AuthContext>
}

export function useAuth(): Auth {
  const auth = use(AuthContext)
  if (!auth) throw new Error('useAuth must be used inside AuthProvider')
  return auth
}
/** For pages behind the route guard, where somebody is always signed in. */
export function useUser(): User {
  const { user } = useAuth()
  if (!user) throw new Error('No signed-in user')
  return user
}
