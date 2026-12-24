import { useState } from 'react'
import type { FormEvent } from 'react'
import { Navigate } from 'react-router-dom'
import { Building2, ShieldCheck } from 'lucide-react'

import PasswordInput from '../../components/PasswordInput'
import { useAuth } from '../../hooks/useAuth'
import { ApiError } from '../../api/client'

export default function StaffLoginPage() {
  const { login, status } = useAuth()

  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')

    try {
      await login({ username, password })
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 429) {
          setError('Too many login attempts. Please try again later.')
        } else if (err.status === 401) {
          setError('Invalid administrator credentials.')
        } else {
          setError('Unable to sign in. Please try again.')
        }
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
      <section className="w-full max-w-md overflow-hidden rounded-2xl bg-white shadow-xl border border-slate-200">

        <header className="bg-slate-950 text-white px-8 py-10">
          <Building2 size={36} className="mb-5 text-blue-400" />

          <h1 className="text-2xl font-bold">
            Estate Notice
          </h1>

          <p className="text-slate-300 mt-1 text-sm">
            Property Monitoring System
          </p>
        </header>

        <div className="p-8">
          <div className="flex items-center gap-2 text-blue-700 mb-3">
            <ShieldCheck size={20} />
            <span className="text-sm font-medium">
              Staff access
            </span>
          </div>

          <h2 className="text-2xl font-bold text-slate-900">
            Administrator sign in
          </h2>

          <form
            onSubmit={handleSubmit}
            className="mt-7 space-y-5"
          >
            <label className="block text-sm font-medium text-slate-700">
              Username

              <input
                required
                autoComplete="username"
                value={username}
                onChange={e => setUsername(e.target.value)}
                className="mt-2 w-full rounded-lg border border-slate-300 p-3 focus:outline-none focus:ring-2 focus:ring-blue-500"
                placeholder="Enter your username"
              />
            </label>

            <label className="block text-sm font-medium text-slate-700">
              Password

              <PasswordInput
                required
                autoComplete="current-password"
                value={password}
                onChange={e => setPassword(e.target.value)}
                className="mt-2 w-full rounded-lg border border-slate-300 p-3"
              />
            </label>

            {error && (
              <div role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700">
                {error}
              </div>
            )}

            <button
              disabled={busy || status === 'loading'}
              className="w-full rounded-lg bg-blue-700 py-3 font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
            >
              {busy ? 'Signing in...' : 'Sign in'}
            </button>
          </form>

          <p className="mt-6 text-center text-xs text-slate-500">
            Authorized personnel only
          </p>
        </div>
      </section>
    </main>
  )
}
