import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import type { UserProfile } from '../lib/api'
import { PublicLandingPage } from './PublicLandingPage'
import { useSession } from './useSession'

vi.mock('./useSession', () => ({ useSession: vi.fn() }))

function LocationProbe() {
  const { pathname } = useLocation()
  return <output data-testid="pathname">{pathname}</output>
}

function renderLandingPage() {
  return render(
    <MemoryRouter initialEntries={['/']}>
      <Routes>
        <Route path="*" element={<><PublicLandingPage /><LocationProbe /></>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('PublicLandingPage', () => {
  beforeEach(() => {
    vi.mocked(useSession).mockReturnValue({
      user: null,
      state: 'anonymous',
      sessionError: null,
      acceptUser: vi.fn(),
      logout: vi.fn(),
      retrySession: vi.fn(),
    })
  })

  afterEach(() => cleanup())

  it('shows product sections and routes Login and Sign Up to the existing auth pages', () => {
    renderLandingPage()

    expect(screen.getByRole('heading', {
      name: 'Protect Your Content. Understand Your Audience.',
    })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Tools for clearer media decisions' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Built for reviewable decisions.' })).toBeInTheDocument()

    const navigation = screen.getByRole('navigation', { name: 'Primary navigation' })
    fireEvent.click(within(navigation).getByRole('link', { name: 'Login' }))
    expect(screen.getByTestId('pathname')).toHaveTextContent('/login')

    fireEvent.click(within(navigation).getByRole('link', { name: 'Sign Up' }))
    expect(screen.getByTestId('pathname')).toHaveTextContent('/register')

    const heroActions = document.querySelector('.landing-hero-actions')
    fireEvent.click(within(heroActions as HTMLElement).getByRole('link', { name: /Login/ }))
    expect(screen.getByTestId('pathname')).toHaveTextContent('/login')
    fireEvent.click(within(heroActions as HTMLElement).getByRole('link', { name: /Get Started/ }))
    expect(screen.getByTestId('pathname')).toHaveTextContent('/register')
  })

  it('offers authenticated users a dashboard link and supports mobile menu toggling', () => {
    const user: UserProfile = {
      id: 'user-1',
      email: 'creator@example.com',
      full_name: 'Content Creator',
      role: 'producer',
      is_active: true,
      created_at: '2026-01-01T00:00:00Z',
    }
    vi.mocked(useSession).mockReturnValue({
      user,
      state: 'authenticated',
      sessionError: null,
      acceptUser: vi.fn(),
      logout: vi.fn(),
      retrySession: vi.fn(),
    })
    renderLandingPage()

    const dashboard = screen.getAllByRole('link', { name: 'Dashboard' })[0]
    expect(dashboard).toHaveAttribute('href', '/dashboard')
    const menuButton = screen.getByRole('button', { name: 'Open navigation menu' })
    fireEvent.click(menuButton)
    expect(menuButton).toHaveAttribute('aria-expanded', 'true')
    fireEvent.click(screen.getByRole('button', { name: 'Close navigation menu' }))
    expect(screen.getByRole('button', { name: 'Open navigation menu' })).toHaveAttribute(
      'aria-expanded',
      'false',
    )
  })
})
