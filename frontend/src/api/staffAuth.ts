import type { LoginCredentials } from './auth'

import {
  apiRequest,
  initializeCSRF,
  setCSRFToken,
} from './client'

export interface StaffUser {
  id: number
  username: string
  email: string
  first_name: string
  last_name: string
  is_staff: boolean
  is_superuser: boolean
}

interface StaffSession {
  user: StaffUser
  csrf_token: string
}

const BASE = '/internal/auth'

export const staffAuthApi = {
  async login(credentials: LoginCredentials) {
    await initializeCSRF(`${BASE}/csrf/`)

    const response = await apiRequest<StaffSession>(
      `${BASE}/login/`,
      {
        method: 'POST',
        body: JSON.stringify(credentials),
      },
    )

    setCSRFToken(response.csrf_token)

    return response.user
  },

  async profile() {
    const response = await apiRequest<StaffSession>(
      `${BASE}/me/`,
    )

    setCSRFToken(response.csrf_token)

    return response.user
  },

  async logout() {
    await initializeCSRF(`${BASE}/csrf/`)

    await apiRequest(`${BASE}/logout/`, {
      method: 'POST',
    })

    setCSRFToken(null)
  },
}
