import { createContext } from 'react'
import type { UserProfile } from '../lib/api'

export type SessionState = 'loading' | 'authenticated' | 'anonymous' | 'error'

export interface SessionContextValue {
  user: UserProfile | null
  state: SessionState
  sessionError: string | null
  acceptUser: (user: UserProfile) => void
  logout: () => void
  retrySession: () => void
}

export const SessionContext = createContext<SessionContextValue | null>(null)
