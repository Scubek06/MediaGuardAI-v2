import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import {
  getAdminProviders,
  listAdminAuditLogs,
  listAdminUsers,
  overrideAdminProvider,
  probeAdminProviders,
  updateAdminUser,
} from '../lib/api'
import {
  AdminAuditLogsPage,
  AdminOverviewPage,
  AdminProvidersPage,
  AdminUsersPage,
} from './AdminPages'

vi.mock('../lib/api', () => ({
  getAdminProviders: vi.fn(),
  listAdminAuditLogs: vi.fn(),
  listAdminUsers: vi.fn(),
  overrideAdminProvider: vi.fn(),
  probeAdminProviders: vi.fn(),
  updateAdminUser: vi.fn(),
}))

const user = {
  id: 'user-1',
  email: 'producer@example.com',
  full_name: 'Media Producer',
  role: 'producer' as const,
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
}

describe('AdminPages', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.stubGlobal('confirm', vi.fn(() => true))
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows valid navigation links on the administration overview', () => {
    render(<MemoryRouter><AdminOverviewPage /></MemoryRouter>)
    expect(screen.getByRole('link', { name: /User management/ })).toHaveAttribute('href', '/admin/users')
    expect(screen.getByRole('link', { name: /Provider management/ })).toHaveAttribute('href', '/admin/providers')
    expect(screen.getByRole('link', { name: /Audit logs/ })).toHaveAttribute('href', '/admin/audit-logs')
  })

  it('loads, filters, and updates admin users', async () => {
    vi.mocked(listAdminUsers).mockResolvedValue({
      items: [user],
      total: 1,
      limit: 100,
      offset: 0,
    })
    vi.mocked(updateAdminUser).mockResolvedValue({ ...user, role: 'rights_officer' })

    render(<MemoryRouter><AdminUsersPage /></MemoryRouter>)

    expect(await screen.findByText('Media Producer')).toBeInTheDocument()
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search users' }), {
      target: { value: 'rights_officer' },
    })
    expect(screen.getByText('No matching users found.')).toBeInTheDocument()

    fireEvent.change(screen.getByRole('searchbox', { name: 'Search users' }), {
      target: { value: 'producer@example.com' },
    })
    fireEvent.change(screen.getByRole('combobox', { name: 'Role for Media Producer' }), {
      target: { value: 'rights_officer' },
    })
    await waitFor(() => expect(updateAdminUser).toHaveBeenCalledWith('user-1', { role: 'rights_officer' }))
  })

  it('loads providers, runs a probe, and disables an enabled provider', async () => {
    vi.mocked(getAdminProviders).mockResolvedValue({
      embedding_policy: {},
      capabilities: [{
        capability: 'text_generation',
        active_provider: 'gemini',
        degraded: false,
        providers: [{
          name: 'gemini',
          capability: 'text_generation',
          model: 'gemini-2.5-flash',
          host: 'cloud',
          enabled: true,
          configured: true,
          allows_confidential: false,
          cost_tier: 'free',
          circuit_open: false,
          cooldown_remaining_seconds: 0,
          forced: false,
          requests_today: 2,
          tokens_today: 100,
          audio_seconds_today: 0,
          neurons_today: 0,
          remaining_requests_estimate: 100,
          last_error: null,
        }],
      }],
    })
    vi.mocked(probeAdminProviders).mockResolvedValue({
      results: [{ capability: 'text_generation', provider: 'gemini', model: 'gemini-2.5-flash', healthy: true, detail: 'Reachable' }],
    })
    vi.mocked(overrideAdminProvider).mockResolvedValue({})

    render(<MemoryRouter><AdminProvidersPage /></MemoryRouter>)

    expect(await screen.findByText('gemini: enabled')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Disable gemini for text_generation' }))
    await waitFor(() => expect(overrideAdminProvider).toHaveBeenCalledWith('text_generation', { disable_providers: ['gemini'] }))

    fireEvent.click(screen.getByRole('button', { name: 'Probe providers' }))
    expect(await screen.findByText('Provider probes completed.')).toBeInTheDocument()
    expect(await screen.findByText('Reachable')).toBeInTheDocument()
  })

  it('shows audit log loading and empty states honestly', async () => {
    vi.mocked(listAdminAuditLogs).mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 })
    render(<MemoryRouter><AdminAuditLogsPage /></MemoryRouter>)
    expect(screen.getByRole('status')).toHaveTextContent('Loading audit logs')
    expect(await screen.findByText('No audit events have been recorded.')).toBeInTheDocument()
  })
})
