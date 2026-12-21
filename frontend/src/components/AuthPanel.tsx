import { useEffect, useState, type FormEvent } from 'react'
import { loginUser, registerUser, resendVerification, verifyEmail, type UserProfile } from '../lib/api'

interface AuthPanelProps {
  user: UserProfile | null
  onAuthenticated: (user: UserProfile) => void
  onLogout: () => void
  onClose?: () => void
  initialMode?: 'login' | 'register'
  onModeChange?: (mode: 'login' | 'register') => void
  onVerificationSuccess?: () => void
}

export function AuthPanel({
  user,
  onAuthenticated,
  onLogout,
  onClose,
  initialMode = 'login',
  onModeChange,
  onVerificationSuccess,
}: AuthPanelProps) {
  const [mode, setMode] = useState<'login' | 'register'>(initialMode)
  const [email, setEmail] = useState('')
  const [verificationEmail, setVerificationEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [verifying, setVerifying] = useState(false)
  const [otp, setOtp] = useState('')
  const [devOtp, setDevOtp] = useState<string | null>(null)
  const [cooldown, setCooldown] = useState(0)
  const [notice, setNotice] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!cooldown) return
    const timer = window.setTimeout(() => setCooldown((value) => Math.max(0, value - 1)), 1000)
    return () => window.clearTimeout(timer)
  }, [cooldown])

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setNotice(null)
    if (mode === 'register' && fullName.trim().length < 2) {
      setError('Full name must contain at least 2 non-space characters.')
      return
    }
    setLoading(true)
    try {
      if (verifying) {
        await verifyEmail({ email: verificationEmail.trim(), otp: otp.trim() })
        setVerifying(false)
        setMode('login')
        setOtp('')
        setDevOtp(null)
        setNotice('Email verified successfully. You can now sign in.')
        if (onVerificationSuccess) onVerificationSuccess()
        else onModeChange?.('login')
        return
      }
      if (mode === 'register') {
        const result = await registerUser({
              email: email.trim(),
              password,
              full_name: fullName.trim(),
              role: 'producer',
            })
        setEmail(result.email)
        setVerificationEmail(result.email)
        setVerifying(true)
        setCooldown(60)
        if (result.dev_otp) {
          setDevOtp(result.dev_otp)
          setOtp(result.dev_otp)
          setNotice(result.message)
        } else {
          setDevOtp(null)
          setNotice('Verification code sent to your email.')
        }
        return
      }
      const res = await loginUser({ email: email.trim(), password })
      onAuthenticated(res.user)
      onClose?.()
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Authentication failed'
      if (!verifying && mode === 'login' && /verif/i.test(message)) {
        setVerifying(true)
        setVerificationEmail(email.trim())
        setNotice('This account needs email verification. Enter the code sent to your email.')
      }
      setError(message)
    } finally {
      setLoading(false)
    }
  }

  if (user) {
    return (
      <div className="panel-card">
        <div className="panel-header">
          <div>
            <p className="eyebrow">ACTIVE SESSION</p>
            <h3>{user.full_name}</h3>
          </div>
          <span className="badge badge-sage">{user.role.replace('_', ' ')}</span>
        </div>
        <p className="muted-copy">
          Signed in as <strong>{user.email}</strong>. Project data is isolated by ownership and
          role-based access control.
        </p>
        <div className="button-row">
          <button className="secondary-button" type="button" onClick={onLogout}>
            Sign out
          </button>
          {onClose && (
            <button className="primary-button" type="button" onClick={onClose}>
              Return to workspace
            </button>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="panel-card">
      <div className="panel-header">
        <div>
          <p className="eyebrow">AUTHENTICATION &amp; RBAC</p>
          <h3>{verifying ? 'Verify your email' : mode === 'login' ? 'Sign in to MediaGuard AI' : 'Create a platform account'}</h3>
        </div>
        {!verifying && <div className="tab-pills">
          <button
            type="button"
            className={mode === 'login' ? 'active' : ''}
            onClick={() => {
              setMode('login')
              setError(null); setNotice(null)
              onModeChange?.('login')
            }}
          >
            Sign in
          </button>
          <button
            type="button"
            className={mode === 'register' ? 'active' : ''}
            onClick={() => {
              setMode('register')
              setError(null); setNotice(null)
              onModeChange?.('register')
            }}
          >
            Register
          </button>
        </div>}
      </div>

      {notice && <p className="muted-copy" role="status">{notice}</p>}
      {verifying && <p className="muted-copy">Verifying: <strong>{verificationEmail}</strong></p>}
      {verifying && devOtp && (
        <p className="alert-success" role="status">
          Local dev verification code: <strong>{devOtp}</strong> (email delivery is disabled in offline demo mode).
        </p>
      )}
      {!verifying && mode === 'register' && verificationEmail && (
        <div className="button-row">
          <span className="muted-copy">Verification is still pending for {verificationEmail}.</span>
          <button className="secondary-button" type="button" onClick={() => { setVerifying(true); setNotice('Enter the code sent to your email.') }}>
            Continue verification
          </button>
        </div>
      )}
      <form className="form-grid" onSubmit={handleSubmit}>
        {!verifying && mode === 'register' && (
          <label className="field">
            <span>Full name</span>
            <input
              type="text"
              required
              minLength={2}
              maxLength={255}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Dr. Raghu Nangunuri"
            />
          </label>
        )}

        {!verifying && <label className="field">
          <span>Email</span>
          <input
            type="email"
            required
            maxLength={254}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="officer@mediaguard.ai"
          />
        </label>}

        {!verifying ? <label className="field">
          <span>Password</span>
          <input type="password" required minLength={mode === 'register' ? 8 : 1} maxLength={128} value={password}
            onChange={(e) => setPassword(e.target.value)} placeholder="Minimum 8 characters" />
        </label> : <label className="field">
          <span>6-digit verification code</span>
          <input type="text" required inputMode="numeric" pattern="\d{6}" maxLength={6} autoComplete="one-time-code"
            value={otp} onChange={(e) => setOtp(e.target.value.replace(/\D/g, '').slice(0, 6))} placeholder="Enter code" />
        </label>}

        {error && <p className="alert-error" id="auth-error" role="alert">{error}</p>}

        <div className="button-row">
          <button className="primary-button" type="submit" disabled={loading}>
            {loading ? 'Please wait...' : verifying ? 'Verify email' : mode === 'login' ? 'Sign in' : 'Create account'}
          </button>
          {verifying && <button className="secondary-button" type="button" disabled={loading || cooldown > 0} onClick={async () => {
            setLoading(true); setError(null)
            try {
              const targetEmail = (verificationEmail || email).trim()
              const result = await resendVerification(targetEmail)
              setCooldown(60)
              if (result.dev_otp) {
                setDevOtp(result.dev_otp)
                setOtp(result.dev_otp)
              }
              setNotice(result.message || 'A new verification code was sent.')
            }
            catch (err) { setError(err instanceof Error ? err.message : 'Could not resend verification code') }
            finally { setLoading(false) }
          }}>{cooldown > 0 ? `Resend in ${cooldown}s` : 'Resend code'}</button>}
          {verifying && <button className="secondary-button" type="button" disabled={loading} onClick={() => { setVerifying(false); setMode('register'); setError(null); setNotice('Your verification is still pending. You can resume it here.'); onModeChange?.('register') }}>Back to registration</button>}
          {verifying && <button className="secondary-button" type="button" disabled={loading} onClick={() => { setMode('login'); setVerifying(false); setError(null); setNotice(null); onModeChange?.('login') }}>Back to Login</button>}
        </div>
      </form>
    </div>
  )
}
