import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import {
  ApiError,
  clearStoredSession,
  getMe,
  hasStoredSession,
  logoutUser,
  restoreStoredSession,
  type UserProfile,
} from '../lib/api'
import { SessionContext, type SessionState } from './sessionContext'

export function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null)
  const [state, setState] = useState<SessionState>('loading')
  const [sessionError, setSessionError] = useState<string | null>(null)
  const [retryCount, setRetryCount] = useState(0)

  const logout = useCallback(() => {
    void logoutUser().catch(() => undefined)
    setUser(null)
    setSessionError(null)
    setState('anonymous')
  }, [])

  const acceptUser = useCallback((profile: UserProfile) => {
    setUser(profile)
    setSessionError(null)
    setState('authenticated')
  }, [])

  const retrySession = useCallback(() => {
    setSessionError(null)
    setState('loading')
    setRetryCount((count) => count + 1)
  }, [])

  useEffect(() => {
    let active = true
    const handleExpired = () => {
      if (active) {
        setUser(null)
        setSessionError(null)
        setState('anonymous')
      }
    }
    window.addEventListener('mediaguard:session-expired', handleExpired)

    async function initialize() {
      if (!hasStoredSession()) {
        if (active) setState('anonymous')
        return
      }
      try {
        const restored = await restoreStoredSession()
        if (!restored) {
          if (active) {
            setSessionError('The saved session could not be refreshed. Retry or sign in again.')
            setState('error')
          }
          return
        }
        const profile = await getMe()
        if (active) acceptUser(profile)
      } catch (error) {
        if (!active) return
        if (error instanceof ApiError && [401, 403].includes(error.status)) {
          clearStoredSession()
          setUser(null)
          setState('anonymous')
          return
        }
        setSessionError(error instanceof Error ? error.message : 'Session verification failed.')
        setState('error')
      }
    }

    void initialize()
    return () => {
      active = false
      window.removeEventListener('mediaguard:session-expired', handleExpired)
    }
  }, [acceptUser, retryCount])

  const value = useMemo(
    () => ({ user, state, sessionError, acceptUser, logout, retrySession }),
    [user, state, sessionError, acceptUser, logout, retrySession],
  )
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}
