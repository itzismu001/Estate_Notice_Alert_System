import estateLogo from '../../assets/estateguard-logo.png'
import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, Navigate } from 'react-router-dom'

import {
  UserRound,
  Mail,
  LockKeyhole,
  Eye,
  EyeOff,
  KeyRound,
  ArrowRight,
  AlertCircle,
  CheckCircle2,
  LoaderCircle,
} from 'lucide-react'

import { useAuth } from '../../hooks/useAuth'
import { ApiError } from '../../api/client'
import { staffAuthApi } from '../../api/staffAuth'

import './StaffLoginPage.css'

export default function StaffRegisterPage() {
  const { status } = useAuth()

  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [email, setEmail] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [invitation, setInvitation] = useState('')

  const [showPassword, setShowPassword] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [success, setSuccess] = useState(false)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  if (status === 'authenticated') {
    return <Navigate to="/dashboard" replace />
  }

  function showError(message: string) {
    setError(message)
    setAttempt(previous => previous + 1)
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (busy || status === 'loading') return

    setError('')

    if (password !== confirmPassword) {
      showError('Passwords do not match.')
      return
    }

    if (password.length < 12) {
      showError('Use at least 12 characters for your password.')
      return
    }

    setBusy(true)

    try {
      await staffAuthApi.register({
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        email: email.trim(),
        username: username.trim(),
        password,
        password_confirm: confirmPassword,
        invitation_code: invitation.trim(),
      })

      setPassword('')
      setConfirmPassword('')
      setInvitation('')
      setSuccess(true)

    } catch (err) {
      if (err instanceof ApiError) {
        if ([404, 405].includes(err.status)) {
          showError('Registration is not yet enabled.')
        } else if (err.status === 429) {
          showError('Too many attempts. Please try again later.')
        } else if (err.status === 400) {
          showError(
            'Check your registration details and invitation code.'
          )
        } else {
          showError('Unable to create your account.')
        }
      } else {
        showError('Unable to connect to the server.')
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="estate-login">
      <section className="estate-login-card estate-register-card">

        <div className="estate-brand">
          <img
            src={estateLogo}
            alt="EstateGuard - Intelligent Property Protection"
            className="estate-logo-lockup"
          />
        </div>



        {success ? (
          <div className="estate-registration-success">
            <CheckCircle2 size={54} />

            <h1>Account created.</h1>

            <p>Your account is ready. Sign in to access the workspace.</p>

            <Link to="/login" className="estate-submit">
              Continue to sign in
              <ArrowRight size={18} />
            </Link>
          </div>
        ) : (
          <>
            <div className="estate-login-heading">
              <h1>Create account.</h1>
              <p>Join your property monitoring workspace.</p>
            </div>

            <form
              className="estate-login-form"
              onSubmit={handleSubmit}
            >

              <div className="estate-register-row">

                <div>
                  <label htmlFor="first-name">First name</label>

                  <div className="estate-field">
                    <UserRound size={16} />
                    <input
                      id="first-name"
                      value={firstName}
                      onChange={e => setFirstName(e.target.value)}
                      placeholder="First name"
                      autoComplete="given-name"
                      maxLength={150}
                      required
                      disabled={busy}
                    />
                  </div>
                </div>

                <div>
                  <label htmlFor="last-name">Last name</label>

                  <div className="estate-field">
                    <input
                      id="last-name"
                      value={lastName}
                      onChange={e => setLastName(e.target.value)}
                      placeholder="Last name"
                      autoComplete="family-name"
                      maxLength={150}
                      disabled={busy}
                    />
                  </div>
                </div>

              </div>

              <label htmlFor="register-email">Email address</label>

              <div className="estate-field">
                <Mail size={18} />

                <input
                  id="register-email"
                  type="email"
                  value={email}
                  onChange={e => setEmail(e.target.value)}
                  placeholder="Enter your email"
                  autoComplete="email"
                  maxLength={254}
                  required
                  disabled={busy}
                />
              </div>

              <label htmlFor="register-username">Username</label>

              <div className="estate-field">
                <UserRound size={18} />

                <input
                  id="register-username"
                  value={username}
                  onChange={e => setUsername(e.target.value)}
                  placeholder="Choose a username"
                  autoComplete="username"
                  maxLength={150}
                  required
                  disabled={busy}
                />
              </div>

              <label htmlFor="register-password">Password</label>

              <div className="estate-field">
                <LockKeyhole size={18} />

                <input
                  id="register-password"
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  placeholder="At least 12 characters"
                  autoComplete="new-password"
                  maxLength={128}
                  minLength={12}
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
                    ? <EyeOff size={18} />
                    : <Eye size={18} />}
                </button>
              </div>

              <label htmlFor="confirm-password">Confirm password</label>

              <div className="estate-field">
                <LockKeyhole size={18} />

                <input
                  id="confirm-password"
                  type={showConfirm ? 'text' : 'password'}
                  value={confirmPassword}
                  onChange={e => setConfirmPassword(e.target.value)}
                  placeholder="Re-enter your password"
                  autoComplete="new-password"
                  maxLength={128}
                  required
                  disabled={busy}
                />

                <button
                  type="button"
                  className="estate-password-toggle"
                  onClick={() => setShowConfirm(!showConfirm)}
                  aria-label={
                    showConfirm
                      ? 'Hide confirmation password'
                      : 'Show confirmation password'
                  }
                  aria-pressed={showConfirm}
                  disabled={busy}
                >
                  {showConfirm
                    ? <EyeOff size={18} />
                    : <Eye size={18} />}
                </button>
              </div>

              <label htmlFor="invitation-code">Invitation code</label>

              <div className="estate-field">
                <KeyRound size={18} />

                <input
                  id="invitation-code"
                  type="password"
                  value={invitation}
                  onChange={e => setInvitation(e.target.value)}
                  placeholder="Enter your private invitation"
                  autoComplete="off"
                  maxLength={128}
                  required
                  disabled={busy}
                />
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
                className="estate-submit"
                disabled={busy || status === 'loading'}
              >
                {busy ? (
                  <>
                    <LoaderCircle
                      size={19}
                      className="estate-spinner"
                    />
                    Creating account...
                  </>
                ) : (
                  <>
                    Create account
                    <ArrowRight size={19} />
                  </>
                )}
              </button>

            </form>

            <div className="estate-auth-switch">
              Already have an account?{' '}
              <Link to="/login">Sign in</Link>
            </div>
          </>
        )}

      </section>
    </main>
  )
}
