import estateLogo from '../../assets/estateguard-logo.png'
import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, Navigate } from 'react-router-dom'

import {
  UserRound,
  LockKeyhole,
  Eye,
  EyeOff,
  ArrowRight,
  CheckCircle2,
  AlertCircle,
  LoaderCircle,
} from 'lucide-react'

import { useAuth } from '../../hooks/useAuth'
import { ApiError } from '../../api/client'

import './StaffLoginPage.css'

type Phase = 'idle' | 'submitting' | 'success' | 'done'

export default function StaffLoginPage() {
  const { login, status } = useAuth()

  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [phase, setPhase] = useState<Phase>('idle')

  const busy = phase !== 'idle'

  useEffect(() => {
    if (phase !== 'success') return

    const reducedMotion = window.matchMedia(
      '(prefers-reduced-motion: reduce)'
    ).matches

    const timer = window.setTimeout(
      () => setPhase('done'),
      reducedMotion ? 0 : 650
    )

    return () => window.clearTimeout(timer)
  }, [phase])

  if (
    status === 'authenticated' &&
    (phase === 'idle' || phase === 'done')
  ) {
    return <Navigate to="/dashboard" replace />
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (busy || status === 'loading') return

    setError('')
    setPhase('submitting')

    try {
      await login({
        username: username.trim(),
        password,
      })

      setPhase('success')
    } catch (err) {
      setPhase('idle')
      setAttempt(previous => previous + 1)

      if (err instanceof ApiError) {
        if (err.status === 429) {
          setError('Too many login attempts. Please try again later.')
        } else if ([401, 403].includes(err.status)) {
          setError('Invalid credentials or unauthorized staff account.')
        } else {
          setError('Unable to sign in. Please try again.')
        }
      } else {
        setError('Unable to connect to the server.')
      }
    }
  }

  return (
    <main className="estate-login">
      <section className="estate-login-card">

        <div className="estate-brand">
          <img
            src={estateLogo}
            alt="EstateGuard - Intelligent Property Protection"
            className="estate-logo-lockup"
          />
        </div>



        <div className="estate-login-heading">
          <h1>Welcome back.</h1>
          <p>Sign in to your internal workspace.</p>
        </div>

        <form
          className="estate-login-form"
          onSubmit={handleSubmit}
        >
          <label htmlFor="staff-username">
            Username
          </label>

          <div className="estate-field">
            <UserRound size={19} />

            <input
              id="staff-username"
              value={username}
              onChange={e => setUsername(e.target.value)}
              placeholder="Enter your username"
              autoComplete="username"
              required
              disabled={busy}
            />
          </div>

          <label htmlFor="staff-password">
            Password
          </label>

          <div className="estate-field">
            <LockKeyhole size={19} />

            <input
              id="staff-password"
              type={showPassword ? 'text' : 'password'}
              value={password}
              onChange={e => setPassword(e.target.value)}
              placeholder="Enter your password"
              autoComplete="current-password"
              required
              disabled={busy}
            />

            <button
              type="button"
              className="estate-password-toggle"
              onClick={() => setShowPassword(!showPassword)}
              aria-label={showPassword ? 'Hide password' : 'Show password'}
              aria-pressed={showPassword}
              disabled={busy}
            >
              {showPassword
                ? <EyeOff size={19} />
                : <Eye size={19} />}
            </button>
          </div>

          {error && (
            <div
              key={attempt}
              className="estate-login-error"
              role="alert"
            >
              <AlertCircle size={18} />
              <span>{error}</span>
            </div>
          )}

          <button
            type="submit"
            className={`estate-submit ${
              phase === 'success' || phase === 'done'
                ? 'estate-submit-success'
                : ''
            }`}
            disabled={busy || status === 'loading'}
            aria-live="polite"
          >
            {phase === 'submitting' ? (
              <>
                <LoaderCircle
                  size={19}
                  className="estate-spinner"
                />
                Signing in...
              </>
            ) : phase === 'success' || phase === 'done' ? (
              <>
                <CheckCircle2 size={20} />
                Access granted
              </>
            ) : status === 'loading' ? (
              'Checking session...'
            ) : (
              <>
                Sign in
                <ArrowRight size={19} />
              </>
            )}
          </button>
        </form>

        <div className="estate-auth-switch">
          New here? <Link to="/register">Create account</Link>
        </div>

      </section>
    </main>
  )
}
