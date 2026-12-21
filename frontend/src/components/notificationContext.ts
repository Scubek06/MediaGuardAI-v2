import { createContext, useContext } from 'react'

export type NotificationKind = 'success' | 'error' | 'info'

export interface Notification {
  id: number
  kind: NotificationKind
  message: string
}

export interface NotificationContextValue {
  notify: (message: string, kind?: NotificationKind) => void
  dismiss: (id: number) => void
}

export const NotificationContext = createContext<NotificationContextValue | null>(null)

export function useNotifications(): NotificationContextValue {
  const context = useContext(NotificationContext)
  if (!context) throw new Error('useNotifications must be used within NotificationProvider')
  return context
}
