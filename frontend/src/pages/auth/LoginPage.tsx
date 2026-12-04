import PasswordInput from '../../components/PasswordInput'
import { useState } from 'react'
import type { FormEvent } from 'react'

import {
  Link,
  Navigate,
  useNavigate,
} from 'react-router-dom'

import { Building2, LockKeyhole } from 'lucide-react'
import { useAuth } from '../../hooks/useAuth'
import { ApiError } from '../../api/client'

export default function LoginPage() {
  const { login, status } = useAuth()
  const navigate = useNavigate()

  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()

    setBusy(true)
    setError('')

    try {
      await login({ username, password })
      navigate('/dashboard', { replace: true })
    } catch (error) {
      if (error instanceof ApiError) {
        setError(
          error.status === 429
            ? 'Too many attempts. Please try again later.'
            : error.status === 401
              ? 'Invalid username or password.'
              : 'Unable to sign in. Please try again.',
        )
      } else {
        setError('Unable to connect to the server.')
      }
    } finally {
      setBusy(false)
    }
  }

  if (status === 'authenticated') {
    return <Navigate to="/dashboard" replace />
  }

  return (
    <main className="min-h-screen bg-slate-100 grid place-items-center p-5">
      <section className="w-full max-w-md bg-white rounded-2xl border border-slate-200 shadow-sm p-8">

        <div className="flex items-center gap-3 mb-8">
          <Building2 size={38} />

          <div>
            <h1 className="font-bold text-lg">
              Estate Notice Alert System
            </h1>
            <p className="text-sm text-slate-500">
              Customer Portal
            </p>
          </div>
        </div>

        <LockKeyhole className="mb-3 text-slate-600" />

        <h2 className="text-2xl font-bold">
          Welcome back
        </h2>

        <p className="text-slate-500 text-sm mt-2">
          Sign in to search property-related notices.
        </p>

        <form
          onSubmit={handleSubmit}
          className="space-y-4 mt-6"
        >
          <label className="block text-sm font-medium">
            Username

            <input
              required
              autoComplete="username"
              value={username}
              onChange={e => setUsername(e.target.value)}
              className="block w-full mt-2 rounded-lg border border-slate-300 p-3"
            />
          </label>

          <label className="block text-sm font-medium">
            Password

            <PasswordInput
              required

              autoComplete="current-password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              className="block w-full mt-2 rounded-lg border border-slate-300 p-3"
            />
          </label>

          {error && (
            <p role="alert" className="text-sm text-red-600">
              {error}
            </p>
          )}

          <button
            disabled={busy || status === 'loading'}
            className="w-full bg-slate-900 text-white rounded-lg py-3 font-medium disabled:opacity-50"
          >
            {busy ? 'Signing in...' : 'Sign in'}
          </button>
        </form>

        <p className="mt-6 text-center text-sm text-slate-500">
          New customer?{' '}
          <Link
            to="/register"
            className="font-semibold text-blue-700"
          >
            Create account
          </Link>
        </p>
      </section>
    </main>
  )
}
