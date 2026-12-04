import PasswordInput from '../../components/PasswordInput'
import { useState } from 'react'
import type { FormEvent } from 'react'

import {
  Link,
  Navigate,
  useNavigate,
} from 'react-router-dom'

import { Building2 } from 'lucide-react'
import { authApi } from '../../api/auth'
import { ApiError } from '../../api/client'
import { useAuth } from '../../hooks/useAuth'

export default function RegisterPage() {
  const navigate = useNavigate()
  const { status } = useAuth()

  const [form, setForm] = useState({
    username: '',
    email: '',
    password: '',
    confirm_password: '',
  })

  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setError('')

    if (!/^[\p{L}\p{N}_@.+-]+$/u.test(form.username)) {
      setError(
        'Username must not contain spaces or unsupported special characters.',
      )
      return
    }

    if (form.username.length > 150) {
      setError('Username must not exceed 150 characters.')
      return
    }

    if (form.password !== form.confirm_password) {
      setError('Passwords do not match.')
      return
    }

    setBusy(true)

    try {
      await authApi.register(form)

      navigate('/login', { replace: true })
    } catch (error) {
      if (error instanceof ApiError) {
        if (error.status === 429) {
          setError('Too many attempts. Try again later.')
        } else if (error.status === 400) {
          const data = error.data

          if (data && typeof data === 'object') {
            const messages = Object.entries(data)
              .flatMap(([field, value]) => {
                const errors = Array.isArray(value)
                  ? value
                  : [value]

                return errors
                  .filter(item => typeof item === 'string')
                  .map(item =>
                    `${field.replaceAll('_', ' ')}: ${item}`
                  )
              })

            setError(
              messages.join(' | ') ||
              'Please check your registration details.',
            )
          } else {
            setError('Please check your registration details.')
          }
        } else {
          setError('Registration failed. Please try again.')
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

  const fields = [
    {
      name: 'username',
      label: 'Username',
      type: 'text',
      autoComplete: 'username',
    },
    {
      name: 'email',
      label: 'Email address',
      type: 'email',
      autoComplete: 'email',
    },
    {
      name: 'password',
      label: 'Password',
      type: 'password',
      autoComplete: 'new-password',
    },
    {
      name: 'confirm_password',
      label: 'Confirm password',
      type: 'password',
      autoComplete: 'new-password',
    },
  ] as const

  return (
    <main className="min-h-screen bg-slate-100 grid place-items-center p-5">
      <section className="w-full max-w-md bg-white rounded-2xl border border-slate-200 shadow-sm p-8">

        <Building2 size={38} className="mb-4" />

        <h1 className="text-2xl font-bold">
          Create customer account
        </h1>

        <p className="text-sm text-slate-500 mt-2">
          Estate Notice Alert System
        </p>

        <form
          onSubmit={handleSubmit}
          className="space-y-4 mt-6"
        >
          {fields.map(field => (
            <label
              key={field.name}
              className="block text-sm font-medium"
            >
              {field.label}

              {field.type === 'password' ? (
                <PasswordInput
                  required
                  autoComplete={field.autoComplete}
                  minLength={8}
                  value={form[field.name]}
                  onChange={event =>
                    setForm(previous => ({
                      ...previous,
                      [field.name]: event.target.value,
                    }))
                  }
                  className="block mt-2"
                />
              ) : (
                <input
                  required
                  type={field.type}
                  autoComplete={field.autoComplete}
                  value={form[field.name]}
                  onChange={event =>
                    setForm(previous => ({
                      ...previous,
                      [field.name]: event.target.value,
                    }))
                  }
                  className="block w-full mt-2 rounded-lg border border-slate-300 p-3"
                />
              )}
            </label>
          ))}

          <p className="text-xs text-slate-500">
            Use at least 8 characters and avoid common passwords.
          </p>

          {error && (
            <p role="alert" className="text-sm text-red-600">
              {error}
            </p>
          )}

          <button
            disabled={busy || status === 'loading'}
            className="w-full rounded-lg bg-slate-900 py-3 text-white font-medium disabled:opacity-50"
          >
            {busy ? 'Creating account...' : 'Create account'}
          </button>
        </form>

        <p className="mt-6 text-center text-sm text-slate-500">
          Already registered?{' '}
          <Link
            to="/login"
            className="text-blue-700 font-semibold"
          >
            Sign in
          </Link>
        </p>
      </section>
    </main>
  )
}
