import { useState } from 'react'
import { Building2, LogOut, ShieldCheck } from 'lucide-react'

import { useAuth } from '../../hooks/useAuth'

export default function StaffHomePage() {
  const { user, logout } = useAuth()

  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function handleLogout() {
    setBusy(true)
    setError('')

    try {
      await logout()
    } catch {
      setError('Unable to sign out. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="min-h-screen bg-slate-100">
      <header className="flex flex-wrap items-center justify-between gap-4 bg-slate-950 px-6 py-4 text-white">
        <div className="flex items-center gap-3">
          <Building2 size={28} className="text-blue-400"/>

          <div>
            <h1 className="font-bold">Estate Notice</h1>
            <p className="text-xs text-slate-300">
              Administration
            </p>
          </div>
        </div>

        <button
          disabled={busy}
          onClick={handleLogout}
          className="flex items-center gap-2 rounded-lg border border-slate-600 px-4 py-2"
        >
          <LogOut size={17}/>
          {busy ? 'Signing out...' : 'Sign out'}
        </button>
      </header>

      <section className="mx-auto max-w-5xl p-8">
        <h2 className="text-3xl font-bold text-slate-900">
          Welcome, {user?.username}
        </h2>

        <div className="mt-6 rounded-xl border border-slate-200 bg-white p-6">
          <div className="flex items-center gap-3 text-emerald-700">
            <ShieldCheck size={24}/>
            <p className="font-semibold">
              Administrator session verified
            </p>
          </div>

          <p className="mt-3 text-sm text-slate-600">
            You are signed in to the internal property monitoring system.
          </p>
        </div>

        {error && (
          <p role="alert" className="mt-4 text-red-700">
            {error}
          </p>
        )}
      </section>
    </main>
  )
}
