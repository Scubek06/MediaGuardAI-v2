// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthPanel } from './AuthPanel'
import { loginUser, registerUser, resendVerification, verifyEmail } from '../lib/api'

vi.mock('../lib/api', () => ({
  loginUser: vi.fn(), registerUser: vi.fn(), resendVerification: vi.fn(), verifyEmail: vi.fn(),
}))

const mocks = vi.mocked({ loginUser, registerUser, resendVerification, verifyEmail })
const user = { id: '1', email: 'person@example.com', full_name: 'Test User', role: 'producer' as const, is_active: true, created_at: '' }

function setup(initialMode: 'login' | 'register' = 'register') {
  const onAuthenticated = vi.fn()
  const onVerificationSuccess = vi.fn()
  render(<AuthPanel user={null} onAuthenticated={onAuthenticated} onLogout={vi.fn()} initialMode={initialMode} onVerificationSuccess={onVerificationSuccess} />)
  return { onAuthenticated, onVerificationSuccess }
}

describe('AuthPanel email verification', () => {
  beforeEach(() => vi.clearAllMocks())
  afterEach(() => cleanup())

  it('registers without assuming a token and asks for verification', async () => {
    mocks.registerUser.mockResolvedValue({ email: 'person@example.com', message: 'Verification required' })
    const { onAuthenticated } = setup()
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Test User' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'person@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect(await screen.findByText(/verification code sent to your email/i)).toBeTruthy()
    expect(mocks.registerUser).toHaveBeenCalledOnce()
    expect(screen.getByLabelText('6-digit verification code')).toBeTruthy()
    expect(screen.getByText('person@example.com')).toBeTruthy()
    expect(onAuthenticated).not.toHaveBeenCalled()
    expect(loginUser).not.toHaveBeenCalled()
  })

  it('displays backend registration validation errors to the user', async () => {
    mocks.registerUser.mockRejectedValue(new Error('Password: String should have at least 8 characters'))
    setup()
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Test User' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'person@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'short' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))

    expect((await screen.findByRole('alert')).textContent).toContain(
      'Password: String should have at least 8 characters',
    )
  })

  it('disables account creation while registration is pending', async () => {
    let finishRegistration!: (response: { email: string; message: string }) => void
    mocks.registerUser.mockImplementation(
      () => new Promise((resolve) => {
        finishRegistration = resolve
      }),
    )
    setup()
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Test User' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'person@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } })
    const submit = screen.getByRole('button', { name: 'Create account' })
    fireEvent.click(submit)

    expect(submit.hasAttribute('disabled')).toBe(true)
    fireEvent.click(submit)
    expect(mocks.registerUser).toHaveBeenCalledOnce()

    finishRegistration({ email: 'person@example.com', message: 'Verification code sent.' })
    expect(await screen.findByText(/verification code sent to your email/i)).toBeTruthy()
  })

  it('verifies a valid OTP and directs the user to login', async () => {
    mocks.registerUser.mockResolvedValue({ email: 'person@example.com', message: 'Sent' })
    mocks.verifyEmail.mockResolvedValue({ email: user.email, message: 'Email verified. You can now sign in.' })
    const { onVerificationSuccess } = setup()
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Test User' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'person@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))
    fireEvent.change(await screen.findByLabelText('6-digit verification code'), { target: { value: '123456' } })
    fireEvent.click(screen.getByRole('button', { name: 'Verify email' }))
    expect(await screen.findByText(/verified successfully/i)).toBeTruthy()
    expect(mocks.verifyEmail).toHaveBeenCalledWith({ email: 'person@example.com', otp: '123456' })
    expect(onVerificationSuccess).toHaveBeenCalledOnce()
    expect(screen.getAllByRole('button', { name: 'Sign in' }).length).toBeGreaterThan(0)
  })

  it('shows invalid OTP errors', async () => {
    mocks.registerUser.mockResolvedValue({ email: 'person@example.com', message: 'Sent' })
    mocks.verifyEmail.mockRejectedValue(new Error('Invalid or expired verification code'))
    setup('login')
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'person@example.com' } })
    fireEvent.click(screen.getByRole('button', { name: 'Register' }))
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Test User' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))
    fireEvent.change(await screen.findByLabelText('6-digit verification code'), { target: { value: '111111' } })
    fireEvent.click(screen.getByRole('button', { name: 'Verify email' }))
    expect((await screen.findByRole('alert')).textContent).toMatch(/invalid or expired/i)
  })

  it('disables resend during the configured cooldown', async () => {
    mocks.registerUser.mockResolvedValue({ email: 'person@example.com', message: 'Sent' })
    setup()
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Test User' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'person@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))
    await waitFor(() => expect(screen.getByRole('button', { name: /resend in 60s/i }).hasAttribute('disabled')).toBe(true))
    expect(mocks.resendVerification).not.toHaveBeenCalled()
  })

  it('allows verified users to sign in through the existing login path', async () => {
    mocks.loginUser.mockResolvedValue({ access_token: 'a', refresh_token: 'r', token_type: 'bearer', expires_in_seconds: 60, user })
    setup('login')
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: user.email } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } })
    fireEvent.click(screen.getAllByRole('button', { name: 'Sign in' }).at(-1)!)
    await waitFor(() => expect(mocks.loginUser).toHaveBeenCalledOnce())
  })

  it('shows and pre-fills local dev verification code when email delivery is disabled', async () => {
    mocks.registerUser.mockResolvedValue({
      email: 'dev@example.com',
      message: 'Local offline mode: email delivery is disabled.',
      dev_otp: '654321',
    })
    setup()
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Dev User' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'dev@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))

    expect(await screen.findByText(/local dev verification code/i)).toBeTruthy()
    expect(screen.getByText('654321')).toBeTruthy()
    expect((screen.getByLabelText('6-digit verification code') as HTMLInputElement).value).toBe('654321')
  })
})
