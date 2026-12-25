import {
  BrowserRouter,
  Routes,
  Route,
  Navigate,
} from 'react-router-dom'

import { AuthProvider } from './context/AuthProvider'
import { staffAuthApi } from './api/staffAuth'

import ProtectedRoute from './routes/ProtectedRoute'
import StaffLoginPage from './pages/internal/StaffLoginPage'
import StaffHomePage from './pages/internal/StaffHomePage'
import StaffRegisterPage from './pages/internal/StaffRegisterPage'

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider api={staffAuthApi}>
        <Routes>
          <Route
            path="/"
            element={<Navigate to="/dashboard" replace />}
          />

          <Route
            path="/login"
            element={<StaffLoginPage />}
          />

          <Route
            path="/register"
            element={<StaffRegisterPage />}
          />

          <Route element={<ProtectedRoute />}>
            <Route
              path="/dashboard"
              element={<StaffHomePage />}
            />
          </Route>

          <Route
            path="*"
            element={<Navigate to="/" replace />}
          />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  )
}
