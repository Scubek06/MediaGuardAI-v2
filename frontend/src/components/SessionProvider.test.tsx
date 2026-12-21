// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  clearStoredSession,
  getMe,
  hasStoredSession,
  logoutUser,
  restoreStoredSession,
} from '../lib/api'
import { SessionProvider } from './SessionProvider'
import { useSession } from './useSession'

vi.mock('../lib/api', () => ({
  ApiError: class ApiError extends Error {
    status: number

    constructor(message: string, status: number) {
      super(message)
      this.status = status
    }
  },
  clearStoredSession: vi.fn(),
  getMe: vi.fn(),
  hasStoredSession: vi.fn(),
  logoutUser: vi.fn(),
  restoreStoredSession: vi.fn(),
}))

function SessionStateProbe() {
  const { state, sessionError, retrySession, logout } = useSession()
  return (
    <div>
      <p>{state}</p>
      {sessionError && <p role="alert">{sessionError}</p>}
      <button type="button" onClick={retrySession}>Retry</button>
      <button type="button" onClick={logout}>Sign out</button>
    </div>
  )
}

describe('SessionProvider restoration', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(hasStoredSession).mockReturnValue(true)
    vi.mocked(restoreStoredSession).mockResolvedValue(true)
  })

  afterEach(() => cleanup())

  it('stays anonymous on refresh when registration left no stored session', async () => {
    vi.mocked(hasStoredSession).mockReturnValue(false)
    render(
      <SessionProvider>
        <SessionStateProbe />
      </SessionProvider>,
    )
    expect(await screen.findByText('anonymous')).toBeInTheDocument()
    expect(restoreStoredSession).not.toHaveBeenCalled()
    expect(getMe).not.toHaveBeenCalled()
  })

  it('preserves stored credentials on transient verification errors and allows retry', async () => {
    vi.mocked(getMe)
      .mockRejectedValueOnce(new TypeError('Network unavailable'))
      .mockResolvedValueOnce({
        id: 'user-1',
        email: 'producer@example.com',
        full_name: 'Media Producer',
        role: 'producer',
        is_active: true,
        created_at: '2026-01-01T00:00:00Z',
      })

    render(
      <SessionProvider>
        <SessionStateProbe />
      </SessionProvider>,
    )

    expect(await screen.findByRole('alert')).toHaveTextContent('Network unavailable')
    expect(clearStoredSession).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(screen.getByText('authenticated')).toBeInTheDocument())
    expect(clearStoredSession).not.toHaveBeenCalled()
  })

  it('revokes the server session and clears authentication even when revocation fails', async () => {
    vi.mocked(logoutUser).mockRejectedValueOnce(new Error('network error'))
    render(<SessionProvider><SessionStateProbe /></SessionProvider>)
    await screen.findByText('authenticated')
    fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
    expect(await screen.findByText('anonymous')).toBeInTheDocument()
    expect(logoutUser).toHaveBeenCalledOnce()
  })
})
