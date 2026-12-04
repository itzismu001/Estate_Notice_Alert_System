import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'

export default function ProtectedRoute() {
  const { status } = useAuth()

  if (status === 'loading') {
    return (
      <div className="min-h-screen grid place-items-center">
        Checking your session...
      </div>
    )
  }

  if (status === 'error') {
    return (
      <div className="min-h-screen grid place-items-center p-6">
        <div className="text-center">
          <p>Unable to verify your session.</p>

          <button
            onClick={() => window.location.reload()}
            className="mt-4 rounded-lg bg-slate-900 px-5 py-2 text-white"
          >
            Retry
          </button>
        </div>
      </div>
    )
  }

  if (status !== 'authenticated') {
    return <Navigate to="/login" replace />
  }

  return <Outlet />
}
