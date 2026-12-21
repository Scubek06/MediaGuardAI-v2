import { useCallback, useMemo, useState, type ReactNode } from 'react'
import { X } from 'lucide-react'
import { NotificationContext, type Notification, type NotificationKind } from './notificationContext'

let notificationId = 0

export function NotificationProvider({ children }: { children: ReactNode }) {
  const [notifications, setNotifications] = useState<Notification[]>([])

  const dismiss = useCallback((id: number) => {
    setNotifications((current) => current.filter((item) => item.id !== id))
  }, [])

  const notify = useCallback((message: string, kind: NotificationKind = 'info') => {
    const id = ++notificationId
    setNotifications((current) => [...current, { id, kind, message }].slice(-4))
    window.setTimeout(() => dismiss(id), kind === 'error' ? 8000 : 5000)
  }, [dismiss])

  const value = useMemo(() => ({ notify, dismiss }), [notify, dismiss])

  return (
    <NotificationContext.Provider value={value}>
      {children}
      <div className="notification-region" aria-live="polite" aria-label="Notifications">
        {notifications.map((notification) => (
          <div className={`notification-toast notification-${notification.kind}`} role={notification.kind === 'error' ? 'alert' : 'status'} key={notification.id}>
            <span>{notification.message}</span>
            <button type="button" aria-label="Dismiss notification" onClick={() => dismiss(notification.id)}>
              <X size={16} />
            </button>
          </div>
        ))}
      </div>
    </NotificationContext.Provider>
  )
}
