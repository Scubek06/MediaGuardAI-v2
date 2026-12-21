// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, downloadReportFile, logoutUser, registerUser } from './api'

const ACCESS_TOKEN_KEY = 'mediaguard_access_token'
const REFRESH_TOKEN_KEY = 'mediaguard_refresh_token'

describe('logoutUser', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    localStorage.clear()
    vi.unstubAllGlobals()
  })

  it('posts the stored refresh token to the existing logout endpoint and clears credentials', async () => {
    const refreshToken = 'opaque-refresh-token'
    localStorage.setItem(ACCESS_TOKEN_KEY, 'access-token')
    localStorage.setItem(REFRESH_TOKEN_KEY, refreshToken)
    vi.mocked(fetch).mockResolvedValueOnce(
      new Response(JSON.stringify({ message: 'Signed out.' }), { status: 200 }),
    )

    await logoutUser()

    const [url, request] = vi.mocked(fetch).mock.calls[0]
    expect(String(url)).toMatch(/\/auth\/logout$/)
    expect(request?.method).toBe('POST')
    expect(JSON.parse(String(request?.body))).toEqual({ refresh_token: refreshToken })
    expect(localStorage.getItem(ACCESS_TOKEN_KEY)).toBeNull()
    expect(localStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull()
  })

  it('keeps credentials cleared when the backend returns an error', async () => {
    localStorage.setItem(ACCESS_TOKEN_KEY, 'access-token')
    localStorage.setItem(REFRESH_TOKEN_KEY, 'opaque-refresh-token')
    vi.mocked(fetch).mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: 'Logout unavailable' }), { status: 503 }),
    )

    await expect(logoutUser()).rejects.toBeInstanceOf(ApiError)
    expect(localStorage.getItem(ACCESS_TOKEN_KEY)).toBeNull()
    expect(localStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull()
  })

  it('keeps credentials cleared when the network request rejects', async () => {
    localStorage.setItem(ACCESS_TOKEN_KEY, 'access-token')
    localStorage.setItem(REFRESH_TOKEN_KEY, 'opaque-refresh-token')
    vi.mocked(fetch).mockRejectedValueOnce(new TypeError('Network unavailable'))

    await expect(logoutUser()).rejects.toThrow('Unable to reach the MediaGuard AI backend')
    expect(localStorage.getItem(ACCESS_TOKEN_KEY)).toBeNull()
    expect(localStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull()
  })
})

describe('downloadReportFile', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    localStorage.clear()
    vi.unstubAllGlobals()
  })

  it('throws a readable API error when the report download endpoint fails', async () => {
    vi.mocked(fetch).mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: 'Report file missing from storage.' }), { status: 404 }),
    )

    await expect(downloadReportFile('report-1', 'rights.pdf')).rejects.toMatchObject({
      name: 'ApiError',
      status: 404,
    })
  })

  it('reports a network failure without claiming the download succeeded', async () => {
    vi.mocked(fetch).mockRejectedValueOnce(new TypeError('Network unavailable'))

    await expect(downloadReportFile('report-1', 'rights.pdf')).rejects.toThrow(
      'Unable to download this file',
    )
  })
})

describe('registerUser', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('posts the registration payload to the existing endpoint', async () => {
    vi.mocked(fetch).mockResolvedValueOnce(
      new Response(
        JSON.stringify({ message: 'Verification code sent.', email: 'new@example.com' }),
        { status: 202 },
      ),
    )

    await registerUser({
      email: 'new@example.com',
      password: 'ValidPassword123',
      full_name: 'New User',
      role: 'producer',
    })

    const [url, request] = vi.mocked(fetch).mock.calls[0]
    expect(String(url)).toMatch(/\/api\/auth\/register$/)
    expect(request?.method).toBe('POST')
    expect(JSON.parse(String(request?.body))).toEqual({
      email: 'new@example.com',
      password: 'ValidPassword123',
      full_name: 'New User',
      role: 'producer',
    })
  })

  it('shows field-level validation details without exposing submitted values', async () => {
    vi.mocked(fetch).mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: {
            code: 'REQUEST_VALIDATION_ERROR',
            message: 'Request payload or parameters failed validation.',
            details: [
              { loc: ['body', 'password'], msg: 'String should have at least 8 characters' },
            ],
          },
        }),
        { status: 422 },
      ),
    )

    await expect(
      registerUser({
        email: 'new@example.com',
        password: 'short',
        full_name: 'New User',
        role: 'producer',
      }),
    ).rejects.toMatchObject({
      name: 'ApiError',
      message: 'Password: String should have at least 8 characters',
      status: 422,
    })
  })
})
